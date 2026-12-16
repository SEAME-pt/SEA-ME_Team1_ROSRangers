---
title: Decision Register (ADR index)
type: adr-index
status: active
date: 2026-10-12
updated: 2026-12-16
project: SEA autonomous drone
aliases:
  - ADR Register
  - Decisions
tags:
  - adr
  - decisions
---

# Decision Register (ADR index)

> [!info] How this register works
> Every important decision is an ADR, as defined in [[Dev Strategy]] §19 (Status / Context / Decision / Consequences). To change a decision, add a new dated entry to the ADR or write a new ADR that supersedes it. Never edit silently.
> The **"Resolves"** column links each ADR to the open-decision IDs in the communication drafts: **OD-xx** in [[PC_to_ESP]], **FC-xx** in [[ESP_to_FC]], **TF-xx** in [[ThoneFlow]].

## 1. Register

| ADR | Decision | Status | Resolves |
|---|---|---|---|
| [[ADR-001 Message Categories\|ADR-001]] | Five message categories | ✅ Accepted | P1 (amended) |
| [[ADR-002 Message Integrity\|ADR-002]] | Truncated HMAC-SHA256 on every message | ✅ Accepted | OD-11, P2 |
| [[ADR-003 Sequence Acceptance\|ADR-003]] | 32-bit seq + random session ID, newer-only | ✅ Accepted | OD-08, OD-09, P3 |
| [[ADR-004 ESP Failsafe\|ADR-004]] | 250 ms link failsafe, explicit resume | ✅ Accepted (values to confirm) | OD-06/07 (initial), OD-12 (partly), OD-13, P4 |
| [[ADR-005 TCP Session\|ADR-005]] | Session over TCP; UDP decides liveness | ✅ Accepted | OD-14, P5 |
| [[ADR-006 Network\|ADR-006]] | ESP SoftAP, WPA2-PSK, static IPs | ✅ Accepted (ports set in [[Protocol Spec v0]] §7.1, 2026-11-03; flash clock and channels 1–11, 2026-11-19; drone at 80 MHz, 2026-11-26) | OD-17, OD-04, P6 |
| [[ADR-007 Portable Protocol Library and Custom ESP Firmware\|ADR-007]] | Custom firmware + portable C++ lib + Python twin | ✅ Accepted | OD-01, OD-19, FC-07, P7 |
| [[ADR-008 Telemetry Transport\|ADR-008]] | State over UDP; events/logs/acks over TCP | ✅ Accepted | OD-15, supersedes P8 |
| [[ADR-009 ESP to FC Link\|ADR-009]] | UART, MSP, 115200, allow-list | ✅ Accepted (2026-11-30: FC `serial_update_rate_hz = 500`, BrunoBMFT, on conditions, #252; capture 2026-12-04, FC set to 500 on 2026-12-04 after #278 merged) | FC-03, P1 (FC page) |
| [[ADR-010 MSP Override\|ADR-010]] | MSP Override with staged masks | ✅ Accepted with conditions (kill and takeover switches, 2026-10-23; 2026-11-24: takeover = SD held, released = radio only; **2026-12-09: SD 2-position, LED on = pilot, LED off = ground control, start-up warning; throttle stage mask 12 only after #134 and #200; `alt_hold_deadband` 40, #236**) | FC-09, P2 (FC page) |
| [[ADR-011 FC UART Allocation\|ADR-011]] | ESP on UART4; ELRS stays on UART2; **UART1 → MTF-02P** (2026-11-24, the ESP loses its fallback port) | ✅ Accepted (updated 2026-11-24) | FC-02, FC-01 (partly), P3 (FC page) |
| [[ADR-012 ESP UART Pins\|ADR-012]] | UART0 GPIO1/3, never with USB attached | ✅ Accepted with conditions | FC-06, P4 (FC page) |
| [[ADR-013 Wiring and Power\|ADR-013]] | Crossover, 3.3 V logic, FC 5V → ESP 5V | ✅ Accepted (checks pending) | FC-04/05 (partly), P5 (FC page) |
| [[ADR-014 Betaflight Version\|ADR-014]] | **Yes**, upgrade to 2026.6.2 | ✅ Accepted (reflash permission granted 2026-10-14). **Upgrade done 2026-10-28** (update 2026-10-30) | FC-11 (mitigation) |
| [[ADR-015 Gesture Input Source\|ADR-015]] | Ground webcam | ✅ Accepted | n/a |
| [[ADR-016 Flow Sensor Path\|ADR-016]] | **MicoAir MTF-02P** (flow + ToF height) on FC UART1, read by Betaflight, which also does Position Hold; the ThoneFlow is dropped. Height from the DPS310 baro until the sensor is fitted | ✅ Accepted (revised 2026-10-14; **2026-11-24: MTF-02P replaces the ThoneFlow**, not fitted yet) | TF-01, TF-02, TF-11, TF-12 |
| [[ADR-017 Branching Model\|ADR-017]] | The team's `main` + `dev` model ([[Dev Strategy]]) | ✅ Accepted | n/a |
| [[ADR-018 Ground OS and ROS 2\|ADR-018]] | Ubuntu 24.04 + ROS 2 Jazzy | ✅ Accepted | n/a |
| [[ADR-019 Sim Backends\|ADR-019]] | PX4 SITL + Betaflight SITL | ✅ Accepted | n/a |
| [[ADR-020 HIL Runner\|ADR-020]] | Dedicated Pi as self-hosted runner. HIL target = spare ESP, FC in SITL; Wi-Fi tests by time-slicing, no dongle (2026-10-26) | ✅ Accepted (updated 2026-10-26, #61, #48) | n/a |
| [[ADR-021 Removable ESP Connector\|ADR-021]] | ESP soldered directly to FC UART4, no connector (was: removable connector) | ✅ Accepted (team, 2026-10-20), **amended 2026-10-26:** direct soldering (team decision, recorded 2026-11-04, #69) | n/a |
| [[ADR-022 CI Gates and Lint Rules\|ADR-022]] | CI time limits, 90 % gate for the ROS 2 nodes, path filters inside jobs, stricter ruff + shellcheck | ✅ Accepted (2026-10-21, #73, PR #74 merged; golden-vectors hook 2026-11-23, PR #233; 2026-11-24: the 90 % gate covers every package in `ROS_PKGS`; 2026-11-30: cppcheck on the ESP firmware, no clang-tidy, #246) | n/a |
| [[ADR-023 ELRS Firmware Version and Regulatory Domain\|ADR-023]] | Radio and receiver both on ELRS 4.1.0, CE_LBT, team binding phrase | ✅ Accepted (team, 2026-10-21, #22) | n/a |
| [[ADR-024 OTA Firmware Updates\|ADR-024]] | Keep OTA on the flight ESP: two different passwords, refused unless the FC is disarmed and no ground session is open; during an upload the FC cannot arm and no session opens | ✅ Accepted (2026-11-05, #62, PR #145). D1–D3 decided by the team, the upload lock on 2026-11-05 | OD-23 (partly) |
| [[ADR-025 flight_interface Ground Node\|ADR-025]] | The ground node's safety rules: operator-only ARM / RESUME held for 1.5 s of neutral, E-stop with `BYE`, reconnect without ARM, FC state from `FC_HEALTH`, ROS on localhost | ✅ Accepted (#103, PR #187; decided 2026-11-09 to 2026-11-16; §2.4 F1–F29 for #199, 2026-11-23 to 2026-11-26; review notes and F29 2026-11-27) | n/a |
| [[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]] | Module 2 use case: highway maintenance inspection. A ground detector on the drone's video flags what should not be on the road (trained classes + anomaly detection); no gestures in Module 2. Update 2026-12-14: second use case, follow and record (the drone follows a person and records them) | ✅ Accepted: highway inspection by the team and the facilitators (2026-12-14); the follow-and-record update by the team only (2026-12-14, facilitators to be asked, #303); training data open | n/a |

## 2. What changed on 2026-10-12

- The team approved all proposals ("go with the suggestions").
- **Superseded earlier recommendations** in the communication drafts:
  - OD-11: CRC for bench → **HMAC from day one**.
  - OD-14: TCP loss invalidates control → **UDP decides liveness**.
  - OD-17: ground-side access point → **ESP SoftAP**.
  - P8: telemetry fallback → **split by meaning**.
- ADR-016 was **revised** after reading [[ThoneFlow]]. SoftwareSerial is now an experiment, not the plan. *2026-11-24: the ThoneFlow is dropped for the MTF-02P ([[ADR-016 Flow Sensor Path|ADR-016]] update).*
- ADR-017 now follows the team's own [[Dev Strategy]] instead of GitHub Flow.

## 3. What changed on 2026-10-21

- New [[ADR-022 CI Gates and Lint Rules|ADR-022]] (proposed; accepted on 2026-10-21 when PR #74 merged, see §5): CI gates and lint rules, taken while preparing `ci.yaml` for the ROS 2 ground nodes (#73, PR #74).
- [[ADR-017 Branching Model|ADR-017]] has an update. On a PR, `ground-ros2` and `ground-docker` run only when the PR touches the ground code or `ci.yaml`. Pushes are never path-filtered.

## 4. What changed on 2026-10-22

- New [[ADR-023 ELRS Firmware Version and Regulatory Domain|ADR-023]] (accepted 2026-10-21, #22). The RadioMaster Pocket (ELRS 4.1.0, ISM2G4) and the BETAFPV Nano receiver (ELRS 3.3.0, CE_LBT) could not link. Both were flashed to ELRS 4.1.0 CE_LBT with the team binding phrase on 2026-10-21, so the safety pilot's link works. Test record: [[Radio Link Tests]].

## 5. What changed on 2026-10-23

- [[ADR-022 CI Gates and Lint Rules|ADR-022]] is **accepted**: PR #74 was merged into `dev` on 2026-10-21.
- Dated updates, no decision changed:
  - [[ADR-004 ESP Failsafe|ADR-004]]: on link loss the drone levels, it does not hold position. `T_loss` stays 250 ms while #30 is re-measured.
  - [[ADR-006 Network|ADR-006]]: port numbers were still open (set on 2026-11-03, see §7).
  - [[ADR-007 Portable Protocol Library and Custom ESP Firmware|ADR-007]]: one repository.
  - [[ADR-014 Betaflight Version|ADR-014]]: the upgrade may slip to week 3.
  - [[ADR-018 Ground OS and ROS 2|ADR-018]]: PX4 check closed.
  - [[ADR-023 ELRS Firmware Version and Regulatory Domain|ADR-023]]: the UIDs shown are the pre-update values.
- [[ADR-010 MSP Override|ADR-010]] names two radio switches (team decision): the **kill switch** (SA, disarms) and the **takeover switch** (MSP Override off, radio only).

## 6. What changed on 2026-10-27 and 2026-10-30

- Dated update, no decision changed: [[ADR-015 Gesture Input Source|ADR-015]]. Gestures still come from the ground webcam; `gesture_node` now reads two hands with MediaPipe Holistic and only counts a raised arm (wrist above elbow), #81.
- Not an ADR: `mission_node` no longer asks for a landing when the operator or the recogniser is gone; it hovers. Recorded in [[04 Mission Node]] §10, `safety-critical`, waiting for a team review.
- 2026-10-30, dated update, no decision changed: [[ADR-014 Betaflight Version|ADR-014]]. The FC runs 2026.6.2 since 2026-10-28. The 4.5.1 hover baseline was not recorded (incident #126), so #23 is redone on 2026.6.2. MSP Override flight conditions: [[Safety Rules]] #14.

## 7. What changed on 2026-11-03

- Not an ADR: [[Protocol Spec v0]] is **accepted** (v1.0) at the design review of 2026-11-03 (Guilherme, Bruno, Paulo; GitHub #97).
  - **OD-04** resolved: UDP 5759 control and telemetry, TCP 5759 session, 5760 reserved (spec §7.1). Completes [[ADR-006 Network|ADR-006]].
  - **OD-06** resolved: `T_fresh` = 150 ms, separate from `T_loss` (spec §7.2). [[ADR-004 ESP Failsafe|ADR-004]] is unchanged: `T_loss` stays 250 ms.
  - Configuration key ranges and the v0 keys (spec §7.3), and the test vector list (spec §6).
  - Items left open by the review: decided on 2026-11-05 (#142, spec §7.5, v1.1). Wi-Fi re-association is still open, to be settled with the gateway firmware (#101).
- 2026-11-05, decision **extended**: [[ADR-002 Message Integrity|ADR-002]] uses one key per direction (`"g2e"` / `"e2g"`, derived from the session key), so a node refuses its own frames sent back to it (#150, spec v1.2).

## 8. What changed on 2026-11-04 to 2026-11-06

- New [[ADR-024 OTA Firmware Updates|ADR-024]] (accepted 2026-11-05, #62, PR #145). The team decided to keep OTA, to allow it only while the drone is not flying (powered on is fine), and to require credentials. On 2026-11-05 the team added the upload lock: when an upload starts the ESP re-checks a fresh `MSP_STATUS`, sends `MSP_SET_ARMING_DISABLED` so the FC cannot arm, and refuses `HELLO` until the update ends. Flight builds keep OTA (D4) and the written procedure (D5) were accepted by the approving review of PR #145; its follow-ups (the lock is released at every boot, ArduinoOTA keeps the bridge sockets open, more bench cases) were applied in PR #153.

- 2026-11-06, decision **extended**: [[ADR-005 TCP Session|ADR-005]]: a new `HELLO` does not end the current session; the new session is pending until its first valid frame (#156). No wire change.

## 9. What changed on 2026-11-16

- New [[ADR-025 flight_interface Ground Node|ADR-025]] (#103, PR #187): the decisions for the `flight_interface` node, taken by the safety pilot on 2026-11-09 / 2026-11-10 and by the team on PR #187 (2026-11-12), moved here from the PR's `DECISIONS.md`. K6 follows the safety pilot's change on PR #191 (ARM and RESUME held for 1.5 s of neutral, 3 s timeout); E6.2 (how `FC_HEALTH` and the events give the FC state) and E1.2 (simulation on `SUBNET` discovery) were added on 2026-11-16. A7 (an error in the node's tick latches the E-stop) was decided by the safety pilot on the PR #187 review, the same day.

## 10. What changed on 2026-11-18 and 2026-11-19

- 2026-11-18, decision **extended**: [[ADR-025 flight_interface Ground Node|ADR-025]] E3.2: the `flight_interface` container mounts only the PSK (`psk.json`, written by `make psk-file`), never the whole `secrets.json` with the Wi-Fi and OTA passwords (#186 PR B, from the PR #211 review).
- 2026-11-18, decision **changed**: [[ADR-025 flight_interface Ground Node|ADR-025]] E1.3: each compose mode (demo, sim, real) has its own ROS domain and discovery range, set in its git-ignored env file `drone/ground/env/<mode>.env` with the values the safety pilot gives. Replaces E1's domain 42 for the containers (#186 PR B).
- 2026-11-19, decision **clarified**: [[ADR-025 flight_interface Ground Node|ADR-025]] E1.4: E1's domain 42 stays only as the default of the native launch files run on the host without Docker (#186 PR B).

## 11. What changed on 2026-11-23

- 2026-11-23, decisions **added**: [[ADR-025 flight_interface Ground Node|ADR-025]] §2.4 F1–F19 for #199 (controller + PX4 backend): measured velocity on `/estimate/velocity` (F1), masks 8 / 11 / 15 in the simulation with the pilot's axes filled by the `px4` backend (F2), a `px4` backend in a simulation-only `flight_interface` image (F3), a 15° roll / pitch ground cap (F4), `px4_offboard_bridge` deleted once the hold test passes (F5), nothing changes on the real drone (F6), a velocity loop only (F7); neutral = `active` false, also for the K6 window (F8), the velocity ceilings in the controller (F9), the controller active whenever its inputs are fresh (F10), staleness checked in the controller and the guard (F11), the controller in the demo too (F12), the `px4` backend filling the ESP's `/flight/state` fields so the guard has one code path (F13), throttle within hover ± 0.15 under mask 15 (F14), shared values repeated in each node's section and checked to agree (F15; first a `/**:` section, changed the same day because it stopped `-p backend:=loopback` from overriding `backend: esp` in `make real-dry`), `hover_throttle` 0.0 = not measured = inactive (F16), a `reason` field on `/control/attitude_setpoint` (F17), the guard clamps an out-of-limit setpoint with a warning and drops a malformed one (F18), neutral in the simulation = PX4's own zero-velocity hold (F19). Dated notes on §1's guard limits (F9), C1.1 (the attitude signs are REP-103, as `/fc/attitude`; the `reason` field), C1.2 (PX4's estimate counts in SITL only), C1.4 (the cap value), C1.5, C2 (F8) and E1.2 (the simulation will run `flight_interface`).
- Decision **extended**: [[ADR-022 CI Gates and Lint Rules|ADR-022]]: a local pre-commit hook `golden-vectors` runs `drone/tests/vectors/generate.py --check`, so the `lint` job now fails when the committed vectors and their independent generator disagree (#232, PR #233).

## 12. What changed on 2026-11-24

- 2026-11-24, decisions **added**: [[ADR-025 flight_interface Ground Node|ADR-025]] §2.4 F20–F25 for #199 Phase 7 (`make sim` through the controller and `flight_interface`): the simulation's hover throttle is 0.60, PX4's own value for the x500 (F20; changed the same day to 0.73, measured in attitude Offboard: with 0.60 the drone sank); the simulation's `flight_interface` image builds `px4_msgs` from source in a `sim` stage (F21); `sim_start.sh` configures and activates `flight_interface`, then waits for the Offboard stream before it asks for Offboard (F22); take-off to 1.0 m (F23; changed the same day to 2.0 m: PX4 calls the heading good for control only above 1.5 m, so the hold test descends to 1.0 m through the controller); the simulation's mask only in `config/sim.yaml`, no `MASK` in `make sim` (F24); `make sim-smoke` checks REQ-SAF-017 at `mission_node`'s output and REQ-SAF-018 on `/control/attitude_setpoint` (F25). Dated note on F1 the same day: in the simulation the vertical measured velocity is PX4's `z_deriv`, not its biased `vz`.
- 2026-11-24, decisions **added**: [[ADR-025 flight_interface Ground Node|ADR-025]] F26–F27 for #199 Phase 8: the SITL hold test is `make sim-hold`, descending to about 1.0 m by gesture, judged on Gazebo ground truth from the hold's start point, 3 runs in a row (F26); sim-tuned gains only in `config/sim.yaml` (F27).
- 2026-11-24, decision **added**: ADR-025 F28, the controller's gains and limits can be changed live with `ros2 param set`, checked like at start-up. Decision **changed**: F12, the demo runs no controller. Note on F21: `px4_msgs` built in its own image stage. Decision **changed**: F2, a simulated pilot in the `px4` backend flies the axes the ground does not own (masks 8, 11), since a fixed hover throttle let the simulated drone fly away.

## 13. What changed on 2026-11-25

- 2026-11-25, note on [[ADR-025 flight_interface Ground Node|ADR-025]] F19 (#199): the `px4` backend's neutral holds the position and heading where it started (a position setpoint), not only a zero velocity, which climbed in SITL with PX4's biased `vz`. Simulation only.

## 14. What changed on 2026-11-26

- 2026-11-26, notes on [[ADR-025 flight_interface Ground Node|ADR-025]] (#199, from the branch's test report, BrunoBMFT): F19, an axis empty when the hold point froze is filled by the first fresh value; F11 **changed**, the controller's target must be fresh at the next tick, like the guard's; F13, the `px4` drone state's `rx_time` is PX4's last position, not the poll time; F28 **changed**, `hover_throttle` may go to 0.0 (a pause) and back live; A1, the `px4` E-stop answer says there is no BYE; F26, `make sim-hold` checks who held and has a neutral phase; F25, `make sim-smoke` checks heading, drift after the loss, a missing mask and non-finite samples; F8, the `px4` neutral is a position hold. Simulation only, except F11 and F28, which apply to the controller in every mode.
- 2026-11-27, notes on [[ADR-025 flight_interface Ground Node|ADR-025]] (#199, PR #253 review, BrunoBMFT): F10, the controller's integrators run only while `/flight/state` (fresh within 0.5 s) says its output is applied, so nothing winds up while the pilot or PX4 flies; F28, each integrator stores its term, so a live `ki` change does not jump the output; F4 and C1.4, the 15° cap is per axis (about 21° on a diagonal); A7, the sim E-stop answer says PX4 keeps the last setpoint when no neutral went out; E1.4, the tests' ROS domains move to 60–101 and a mode may not use them; F26, the neutral-phase box is centred on the position at the pause and watched without gaps, and the 60 s hold is what verifies REQ-NAV-001; F19, neutral is calmer in the simulation than on the drone. [[ADR-019 Sim Backends|ADR-019]] §2: the Betaflight SITL adapter test is planned, not done (note). No safety decision changed.
- 2026-11-27, new decision F29 in [[ADR-025 flight_interface Ground Node|ADR-025]] (#199, PR #253 review, ThiagoTEP, BrunoBMFT): on the real drone the cascade controller is not used; Betaflight Position Hold holds position ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-24) and gestures will nudge it through MSP Override on roll / pitch (needs a roll / pitch mask and #236, flown only after the cage, #239). The controller is simulation-only; #200 is an MTF-02P bench check, not a ground velocity estimator, so F6 holds. Lifting F6 would need a ground velocity source, #254 merged (#252) and #236. Pointers added to C1.2, F1, F6, F7, F10, F16 and §3.

## 15. What changed on 2026-11-30

- Decision **extended**: [[ADR-022 CI Gates and Lint Rules|ADR-022]]: the `esp-firmware` job runs cppcheck on the firmware (`pio check`, every built env, fails on any finding). clang-tidy can't parse the firmware with the Arduino core's xtensa headers, so it stays on the protocol library only (#246).

- Decision **extended**: [[ADR-009 ESP to FC Link|ADR-009]]: the FC answers MSP at 500 Hz (`serial_update_rate_hz = 500`, was the default 100), so the ESP's polls are no longer starved by RC; on the condition that a `tasks` capture while the ESP streams shows no worse load. Condition met 2026-12-04 (BrunoBMFT on #252): 65 % at 500 Hz against 63 % at 100 Hz, same session, battery in; ADR-009 keeps both baselines (51 % USB only, 63 % battery in and ESP streaming). The FC stays at 100 until #278 merges, then is set to 500 (set 2026-12-04 11:53, `diff_all_2026-12-04_115330.txt` identical to `101445`). [[ADR-010 MSP Override|ADR-010]]: pointer, `override_active` needs that fresh status (#252, BrunoBMFT).

## 16. What changed on 2026-12-14

- New [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]: the Module 2 application is highway maintenance inspection. The drone-camera detector looks for anything on the road that should not be there or differs from normal, instead of a placeholder marker, with both a trained detector and anomaly detection. Gestures are dropped for Module 2 ([[ADR-015 Gesture Input Source|ADR-015]] update). The facilitators accept the use case. Training data, the detections' topic and what flies the drone are open ([[Open Questions]] §2).
- [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] updated: Module 2 has **two use cases**. The original follow-and-record use case (the drone follows a person and records them, with a person detector on the drone's video) stays next to highway inspection (ADR-026 §2.1, team). Team decision only; the facilitators are asked in #303. Still no gestures. The follow target is clamped to the flight-area bounds (draft REQ-SAF-027); the followed person stays outside the cage net or is a stand-in ([[Safety Rules]] #18, binding). New draft REQs: REQ-SW-011, REQ-NAV-007, REQ-SAF-027 (#312). Follow distance and speed (#315) and the `v0.2.0` split are open.

## 17. What changed on 2026-12-15

- **Proposed, not accepted** (ThiagoTEP, #236, PR #320; the team and the safety pilot decide):
  - [[ADR-014 Betaflight Version|ADR-014]] update 2026-12-15: the FC runs `seame_min1`, a local build of 2026.6.2 with the rangefinder floor `RANGEFINDER_MIN_ALT_CM` 10 → 1. The stock floor leaves the FC height without a measurement in the first ~15 cm. Until the team decides, the cloud build stays the decision, and the FC goes back to it if the team says no.
  - [[ADR-016 Flow Sensor Path|ADR-016]] update 2026-12-15: `altitude_source = RANGEFINDER_ONLY` (MTF-02P only, barometer skipped) instead of `RANGEFINDER_PREFER`.
  - Evidence for both: `drone/config/betaflight/2026.6.2/CHANGELOG.md`.
- Fact recorded in ADR-014: DFU on this FC only works with the battery out, because the MTF-02P on UART1 (PA10) takes over the STM32 ROM bootloader.
- **Proposed** (software owner, #236, PR #320): [[ADR-010 MSP Override|ADR-010]] update 2026-12-15: the PC take-off engages ALTHOLD on the ground, climbs and lands at 20 cm/s with sticks computed from the FC's `diff all`, and lands by itself after a 60 s hold. FC settings approved for the first tests: `ap_hover_throttle` 1230, `ap_throttle_max` 1500, `alt_hold_climb_rate` 5, `debug_mode` AUTOPILOT_ALTITUDE (not yet written to the FC). SD handed back in the air: hold, and an interrupted PC flight lands by itself `--hold-s` later; ground or air is one decision taken on evidence only; a landing ends only with the FC altitude target (`debug[2]`, with ALTHOLD on) down and evidence that the drone came down, and a floor reading is the ground only with an FC target that ALTHOLD held since before it (else a disarm with SA); a red alarm when the FC target and altitude are more than 60 cm apart (a false reading or a fall).

## 18. What changed on 2026-12-16

- **Proposed** (software owner, #236, PR #320): [[ADR-010 MSP Override|ADR-010]] update 2026-12-16: `pc_hold.py` never sends throttle low while the FC is armed or its armed state is unknown. Landings and every other ground decision end in LANDED (land stick, HOLD on) until the pilot disarms with SA; the only exception is idle before the first take-off of an arm the PC saw start disarmed.
- **Proposed** (#236, PR #320 review): [[ADR-004 ESP Failsafe|ADR-004]] update 2026-12-16: after a boot the ESP sends no RC until the FC is seen disarmed, so an ESP reboot in the air no longer sends throttle 1000 to an armed FC.
- Hardware owner (ThiagoTEP, 2026-12-16, PR #320), in [[ADR-010 MSP Override|ADR-010]]: the PC take-off target stays 1.0 m and `ap_throttle_max` 1500 (the team voted 0.7 m and 1450 on 2026-12-15). [[Safety Rules]] §3: no fixed official safety pilot; the drone flies only from the PC, and any of the 4 team members can hold the radio (SA, SD).

## 19. Still open

See [[Open Questions]] and the remaining **Open** rows in [[PC_to_ESP]] §12, [[ESP_to_FC]] §12.2 and [[ThoneFlow]] §10.2.

## 20. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **HIL** | Hardware-in-the-Loop: testing that connects real or emulated hardware to a simulator. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **TCP** | Transmission Control Protocol: reliable, ordered, connection-oriented transport. |
| **Telemetry** | Periodic data sent from a system to report state, measurements, or health. |
| **UDP** | User Datagram Protocol: connectionless transport suited to refreshed, time-sensitive data. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **CRC** | Cyclic Redundancy Check: a checksum that detects accidental corruption (not tampering). |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **HMAC** | Hash-based Message Authentication Code: a keyed tag that proves a message came from someone holding the key (ADR-002 uses a truncated HMAC-SHA256). |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
| **PX4** | An open-source flight-control stack, used here only in simulation (PX4 SITL + Gazebo). |
| **CI** | Continuous Integration: automated validation of proposed changes. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **CE_LBT** | EU regulatory domain of ELRS 2.4 GHz: listens before it transmits (Listen Before Talk). |
| **Betaflight** | The open-source FC firmware on the drone: 2026.6.2 installed since 2026-10-28, 4.5.1 before (ADR-014). |
| **ESP** | The ESP-12F module (ESP8266) on the drone: the Wi-Fi bridge between the ground PC and the FC, wired to FC UART4. |
| **MSP Override** | Betaflight feature that lets MSP supply the values of selected RC channels, while ELRS stays the primary receiver (ADR-010). |
| **SoftAP** | Software access point: the ESP creates its own Wi-Fi network that the ground PC joins (ADR-006). |
| **WPA2-PSK** | Wi-Fi security mode where every client uses the same pre-shared key (the ESP SoftAP, ADR-006). |
| **PSK** | Pre-shared key: a secret agreed in advance (Wi-Fi password, HMAC key). Never committed. |
| **Binding phrase** | The secret that pairs an ELRS radio with the receiver. Kept by the team outside GitHub (ADR-023). |
| **OTA** | Over-the-air: flashing the ESP firmware over Wi-Fi instead of USB (env `esp_ota`, ADR-024). |
| **STREAMING** | Link state in which the ground sends setpoints in an open session ([[ESP Link State Machine]]). |
| **HELLO** | The first message of a ground session ([[Protocol Spec v0]] §3). |
| **MSP_STATUS** | MSP message from the FC that includes the arming flags. |
| **MSP_SET_ARMING_DISABLED** | MSP 99: value 1 stops the FC from arming, value 0 allows it again (ADR-024). |
| **Mask** | `msp_override_channels_mask`: which stick channels the ground controls (8 = yaw, 11 = roll+pitch+yaw, 15 = all four; 12 = throttle+yaw, proposed for the throttle stage, props-off bench only, [[ADR-010 MSP Override\|ADR-010]] update 2026-12-09). |
| **Kill switch** | SA on the RadioMaster, which is also the ARM switch: releasing it disarms and stops the motors ([[Radio Link Tests]] RL-12). |
| **Takeover switch** | The MSP Override switch on the radio: turning it off ends ground control, and from then on the drone takes commands only from the radio (ADR-010). It is **SD**, a 2-position switch on CH8 (AUX4): **LED on = pilot**, radio only; LED off = ground control may run (ADR-010 update 2026-12-09, #236). The radio warns at power-on unless SD is in the pilot position. |
