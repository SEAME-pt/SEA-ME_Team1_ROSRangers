---
title: Open Questions
type: tracking
status: active
date: 2026-10-12
updated: 2026-12-17
project: SEA autonomous drone
tags:
  - questions
---

# Open Questions

> [!note] The remaining **Open** items in the communication drafts are tracked there: [[PC_to_ESP]] §12, [[ESP_to_FC]] §12.2, [[ThoneFlow]] §10.2. This page lists questions for people (instructors, team) and things to check physically.

---

## 1. Answered (2026-10-12)

| # | Question | Answer → effect |
|---|---|---|
| 1 | Exposed UART pads? | T1, R1, R2, R3, T4, R4 (+CAM, SCL, SDA, power) → [[ADR-011 FC UART Allocation\|ADR-011]] |
| 2 | Baro present? | **Yes, DPS310 detected.** `status` 2026-10-13/14: `I2C:1`, `BARO=DPS310`, 0 I2C errors. ALTHOLD is possible if it fits the 2026.6.2 build → [[ADR-014 Betaflight Version\|ADR-014]] |
| 3 | ESP board? | ESP → [[ADR-012 ESP UART Pins\|ADR-012]] |
| 4 | Upgrade Betaflight? | **Yes** → [[ADR-014 Betaflight Version\|ADR-014]] |
| 5 | Gestures OK for Module 2? | Yes → [[00 Node Overview\|Node Overview]]. *2026-12-14: no gestures in Module 2, highway inspection instead ([[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]]); follow and record kept as a second use case ([[ADR-026 Module 2 Use Case Highway Inspection\|ADR-026]] §2.1, update 2026-12-14).* |
| 6 | GitFlow mandatory? | No → the team's [[Dev Strategy]] model ([[ADR-017 Branching Model\|ADR-017]]) |
| 7 | HIL runners? | Pis/Arduinos available, concept new → [[HIL Runner]] |
| 8 | Ground OS? | Linux → [[ADR-018 Ground OS and ROS 2\|ADR-018]] |
| 9 | Where is the gesturing person? | Coding room, not the cage → [[ADR-015 Gesture Input Source\|ADR-015]] |
| 10 | When did SEA:ME start? | 7 Oct 2026 → dates corrected in [[Study Plan v2]] and [[Roadmap to April 2027]] |
| 11 | Reflash Betaflight and the ESP? | **Yes** (2026-10-14) → 2026.6.2 upgrade ([[ADR-014 Betaflight Version\|ADR-014]]) and custom ESP firmware ([[ADR-007 Portable Protocol Library and Custom ESP Firmware\|ADR-007]]) can go ahead |
| 12 | Lab self-hosted runners? | **None** (2026-10-14). We build our own → [[ADR-020 HIL Runner\|ADR-020]], [[HIL Runner]] |
| 13 | Mandated ROS 2 distro? | **No** (2026-10-14) → Jazzy stays ([[ADR-018 Ground OS and ROS 2\|ADR-018]]) |
| 14 | ToF rangefinder or extra MCU? | **Neither** (team, 2026-10-14). No rangefinder in the lab → height from the DPS310 baro. No MCU (no companion computer on the drone) → [[ADR-016 Flow Sensor Path\|ADR-016]]. **2026-11-24:** the facilitators supplied a MicoAir MTF-02P (flow + ToF height), so height comes from its rangefinder once fitted ([[ADR-016 Flow Sensor Path\|ADR-016]] update) |

### 1.1 Answered (2026-10-16, GitHub #16)

| # | Question | Answer → effect |
|---|---|---|
| 15 | ELRS wires on R2/T2? | **Yes** (team, multimeter, 2026-10-16) → [[2.5 Drone]] #22 is now High certainty, UART2 stays ELRS ([[ADR-011 FC UART Allocation\|ADR-011]]) |
| 16 | T4/R4 reach the MCU, no shorts? | **Yes** (team, multimeter, 2026-10-16): continuity to the MCU side, no short to the neighbouring pads → T4/R4 are cleared for the ESP ([[ADR-011 FC UART Allocation\|ADR-011]], [[Wiring and Pinout]]) |
| 17 | What are the CAM and DV5V pads? | From the OddityRC wiring diagram ([vendor diagram](https://www.rotorama.com/cms/assets/docs/6d96909d797b5e734f781ca47138a567/35018-0/6x.jpg)): **CAM** = analog camera video input (to the AT7456E OSD). **DV5V** = the 5 V pad the diagram uses to power the receiver (TBS, ELRS or SBUS). Neither is a control or UART pad. The Betaflight target has no camera-control pin (`CAMERA_CONTROL_PIN` is commented out). → [[Wiring and Pinout]] §1 |

## 2. Still open

### For instructors
- [x] Permission to reflash Betaflight (and the ESP) on the lab drones. → Yes (#11 above)
- [x] Does the lab already have self-hosted runners with drone hardware? → No, we build our own (#12 above)
- [x] Spare ESP for the HIL bench? → Yes: the team has one spare ESP and may use it for HIL (2026-10-22, [[ADR-020 HIL Runner|ADR-020]]). It is on the HIL Pi (GitHub #48).
- [x] Spare FC for the HIL bench? → No (2026-10-20, GitHub #34). FC-side HIL uses Betaflight SITL or the flight unit on the bench (GitHub #61).
- [x] Does the class mandate a ROS 2 distro? → No (#13 above)
- [x] Can we add a ToF rangefinder (height) or a small MCU for the flow sensor? → Neither: baro for height, no MCU (#14 above). 2026-11-24: MTF-02P supplied, see #14

### Physical checks
- [x] **Baro:** DPS310 detected in `status`, and the Sensors tab altitude follows the board when raised/lowered (2026-10-14, GitHub #15).
- [x] ELRS wires really on R2/T2 (multimeter, [[2.5 Drone]] #22). → Yes (#15 above)
- [x] T4/R4 continuity to the MCU side, no shorts to neighbours. → Yes (#16 above)
- [ ] FC 5V rail: available current for the ESP (FC-05). 2026-11-06: the FC USB alone does not power the ESP (#164); with the battery it runs. The current itself (ESP-S1-08) is still not measured.
- [x] Motor pole count: the FC has `motor_poles = 12`, but 1405 motors are often 14-pole. Count the magnets in one motor bell; if 14, set `motor_poles = 14` (with team approval and a saved `diff all`), because RPM readings and the RPM filter depend on it ([[Betaflight Setup]] §1.2). **Answered 2026-11-27 (#189):** one bell has 12 magnets, so `motor_poles = 12` is right; no change.
- [x] What exactly are the CAM and DV5V pads used for on this board? → camera video in, receiver 5 V (#17 above)
- [x] Is the ELRS red (5 V) wire on **DV5V** or on a **5V** pad? → **5V** (team, 2026-10-16). Moving it to DV5V: GitHub #41.

### Safety
- [ ] **Network isolation for the transparent bridge:** is an isolated network needed, or is the shared SEAME Wi-Fi acceptable? Under evaluation (team, 2026-10-20). Not a rule yet ([[Safety Rules]] §2).
- [x] **Bridge battery vs HIL "no LiPo":** [[Safety Rules]] #13 allows a battery for bridge tests, #10 forbids one on the HIL bench. Conflict when the flight unit is the HIL target (GitHub #61). Resolved 2026-10-26: the HIL bench is the Pi with the spare ESP and the flight unit is never connected to it ([[Safety Rules]] #17, [[ADR-020 HIL Runner|ADR-020]]).
- [x] ~~Name the second trained safety pilot.~~ Resolved 2026-10-23: one trained safety pilot (BrunoBMFT) is enough; the second person at a session rotates ([[Team Tracks]] §2).
- [ ] Can the FC's scheduler stall as SITL's does (#328, 2026-12-15)? The drone runs the same 2026.6.2 scheduler code, and its failsafe checks are inside the block that stops in SITL. The FC loop has no sleep, so a long stall is not expected, but nobody has tested it. → [[Testing Strategy]] §4

### Protocol (after the 2026-11-03 review)
Not discussed at the Protocol Spec v0 review for lack of time (#97). Decided in writing on GitHub #142 on 2026-11-05 ([[Protocol Spec v0]] §7.5), except the three items still open below.
- [x] `CONFIG_ACK` message (REQ-COM-018) → `0x22 CONFIG_ACK`, results 0–5 (Info and Safety refusals apart)
- [x] Header `flags` bit 0 "ack requested" → removed, reserved in v0
- [x] Values of `ARM_CONTROL_ACK.result`, `RESUME_ACK.result`, `BYE.reason`, `EVENT.code` → Protocol Spec v0 §3.1
- [x] Values of `STATE.esp_state` → 0 BOOT … 4 LINK_FAILSAFE
- [x] Meaning of `SETPOINT.flags` → reserved in v0
- [x] Key that tags `HELLO_ACK` → the PSK
- [x] `seq` rules for TCP messages and for `HELLO` → per sender, session and transport, from 1
- [x] Range limits beyond the §4 clamps (REQ-COM-002) → the clamps; unknown `mode` rejected; tilt in Betaflight
- [x] Handling of repeated malformed TCP input (REQ-COM-019) → bad tag dropped; bad framing closes TCP
- [x] Default `telemetry_rate_hz` → 25 Hz (was 20)
- [ ] Wi-Fi re-association: retry and backoff (REQ-COM-023), to be settled with the gateway firmware (#101)
- [x] `STATE.rx_rejected` (u16) from a 32-bit counter: saturate or wrap; does a frame with no session open count? → wraps after 65,535 and the ground counts the wraps; no-session frames count (2026-11-16, #149)
- [x] How the per-reason and ADR-003 counters (duplicates, old, gaps) reach the ground → not in v0, total only; revisit in Module 2 (2026-11-16, #149)

### Process
- [ ] **Second track label per issue:** allow one extra `track:` label when a task really belongs to two tracks (e.g. A+B bench tests, B+E ThoneFlow spike), instead of exactly one. Raised 2026-10-26; the team leans towards allowing it. Sprint 2 issues #104 and #108 already use two. Decide at the next weekly; then update the rule in `.claude/skills/new-issue/SKILL.md` and `.claude/skills/incident-report/SKILL.md` (GitHub #110).

### Tests
- [x] Does a 2026.6.2 cloud build with ALTHOLD fit the 512 KB F722? → Yes: 408 935 bytes ([[ADR-014 Betaflight Version|ADR-014]] update 2026-10-30)
- [x] ~~ThoneFlow frame rate (66 vs 25 Hz), byte order and checksum (week 3, [[ThoneFlow]] §9.2).~~ Dropped 2026-11-24: the ThoneFlow is no longer used ([[ADR-016 Flow Sensor Path|ADR-016]]).

### Module 2 (2026-12-14, [[Study Plan v3]])
- [x] **Instructors:** which board is the "target accelerator" for the quantized model: the ground laptop GPU, or a Raspberry Pi 5 with a Hailo board? Does the lab have a Hailo board for us? → The ground laptop GPU (2026-12-14, #303). No Hailo board needed
- [x] **Instructors:** does a classical marker detector (for example ArUco) count as the drone's "detector pipeline"? → Moot: the facilitators accepted highway inspection with a trained detector plus anomaly detection (2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]).
- [ ] **Instructors:** if the cage (#239) is late, is SITL and recorded-video evidence accepted for the drone demos (VIO drift, inspection sweep)? 2026-12-14: the cage is expected on 2026-12-15 and the team sets it up then, so this only matters if that date slips.
- [ ] **Instructors / other teams:** which team and platform for the portability proof, and is their simulation acceptable as a fallback? 2026-12-14 (#303): the choice is ours, the facilitators do not assign a partner. The team has not chosen one yet; decide by 2027-01-22 (#325)
- [ ] **Check:** does Betaflight 2026.6.2 send its own velocity or position estimate over MSP (option 2 of [[Study Plan v3]] §5)? Does it forward the MTF-02P flow to the ground (option 4)? Not checked.
- [ ] **Check (bench, props off):** at what rate does the FC IMU / attitude reach the ground through the ESP, and with what delay against the analog video (needed for VIO, REQ-SEN-003)?
- [ ] **Team, decide by 2027-01-08:** the source of the measured velocity on the real drone for `controller_node` ([[ADR-025 flight_interface Ground Node|ADR-025]] F1, F29; [[Study Plan v3]] §5).

### Module 2: highway inspection (2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]])
- [x] Facilitators: is highway maintenance inspection accepted as the Module 2 use case? → Yes (2026-12-14), without gestures
- [x] Approach: anomaly detection, a detector trained on known classes, or both? → Both (team, 2026-12-14)
- [x] What is "normal"? → A good road: no debris, no accident, no car stopped on the side (team, 2026-12-14)
- [x] Which classes does the detector learn? → `crack`, `pothole`, `vehicle`, `debris`; every `vehicle` on the mock-up is reported, everything else is an anomaly (Dot99, 2026-12-15, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.2, #309)
- [ ] Training data: the final source list (candidates in [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.2, #309), and the edge budget (latency, INT8).
- [x] May we train on the earlier SEA:ME teams' lab-track images? Their repositories state no licence. → Yes: the images were made in the SEA:ME lab, and the SEA:ME contracts make all images SEA:ME's property (Dot99, 2026-12-17, #309)
- [x] **Check (bench, props off):** how far down does the drone camera point with the drone level? → As found it pointed about 22° up; the road detector uses about 24° down, the lowest it goes, so angled datasets fit best (2026-12-15, #309, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.2)
- [ ] **Check (bench, props off):** are mock-up cracks of 3 to 5 cm visible in the drone's video? If not, `crack` is dropped (#330).
- [ ] What flies the drone along the road without gestures, and which ground nodes change how.
- [ ] ROS 2 topic and message for detections (one message for both use cases?).
- [x] One use case or two? → Two: highway inspection and follow and record, the original use case (team, 2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1)
- [ ] Follow and record: person detector (pretrained or trained, #314), follow distance and speed limits (#315), where the recording is stored. The followed person stands outside the cage net or is a stand-in: [[Safety Rules]] #18 already decides it.
- [x] Are both use cases accepted, and are both in the `v0.2.0` demo? → Both accepted by the facilitators for Module 2 (2026-12-14, #303). Both should be shown in the `v0.2.0` demo if possible

### MTF-02P (2026-11-24)
- [x] **Which FC UART** for the MTF-02P? → **UART1**, the only free one (team, 2026-11-24). Recorded in the [[ADR-011 FC UART Allocation|ADR-011]] update 2026-11-24; the ESP loses its spare / fallback port.
- [x] **Who holds position in the cage** ([[Requirements|REQ-NAV-002]])? → **Betaflight** Position Hold with the flow, `poshold_position_source = OPTICALFLOW_ONLY` (team, 2026-11-24, [[ADR-016 Flow Sensor Path|ADR-016]] update).
- [ ] Check on the bench, props off: weight (1.5 or 1.8 g) and current at 5 V (200 mW or 0.5 W) ([[Height Sensor Study]] §3.4).

## 3. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **HIL** | Hardware-in-the-Loop: testing that connects real or emulated hardware to a simulator. |
| **OSD** | On-Screen Display: the chip that draws flight data over the analog camera video. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **MCU** | Microcontroller unit: the processor chip (STM32F722 on the FC, ESP8266 on the ESP module). |
| **ToF** | Time-of-Flight: a rangefinder that measures height with light. The MTF-02P has one (ADR-016, 2026-11-24). |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **RPM** | Motor revolutions per minute, reported by each ESC over bidirectional DShot. |
| **Betaflight** | The open-source FC firmware on the drone: 2026.6.2 installed since 2026-10-28, 4.5.1 before (ADR-014). |
| **Props off** | Propellers physically removed. Required for every bench test ([[Safety Rules]] #1). |
| **Kill switch** | SA on the RadioMaster, which is also the ARM switch: releasing it disarms and stops the motors ([[Radio Link Tests]] RL-12). |
| **Takeover switch** | The MSP Override switch on the radio: turning it off ends ground control, and from then on the drone takes commands only from the radio (ADR-010). It is **SD**, a 2-position switch on CH8 (AUX4): **LED on = pilot**, radio only; LED off = ground control may run (ADR-010 update 2026-12-09, #236). The radio warns at power-on unless SD is in the pilot position. |
| **E-stop** | Emergency stop: when something fails, the drone is brought to a safe stop, in the air or on the ground. The faults it must cover are in [[Testing Strategy]] §2. |
