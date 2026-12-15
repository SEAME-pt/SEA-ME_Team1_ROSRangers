---
title: Study Plan v3 — Module 2
type: plan
date: 2026-12-14
updated: 2026-12-15
status: active
version: 3.0
project: SEA autonomous drone
covers: Module 2 (2026-12-14 – 2027-02-26)
replaces: "Study Plan v2 (Sprint 0 and Module 1), kept as the Module 1 record"
tags: [plan]
---

# Study Plan v3 — Module 2

> [!summary] What this plan is
> - The plan for **Module 2 · Perception, Edge AI & Spatial Computing** (2026-12-14 to 2027-02-26), written for GitHub #243. The Module 1 plan and its results stay in [[Study Plan v2]].
> - Built from the program repo `SEAME-pt/seame-2.0`, folder `M2_Perception-EdgeAI-SpacialCompute` (read 2026-12-14): the common deliverables and the drone demos (§2).
> - Same shape as v2: tracks A–E ([[Team Tracks]]), deliverables owned by a track, not a name, week by week, exit criteria at the end.
> - **Simulation first.** No props-on flight until the flight cage is in the lab ([[Safety Rules]] #21, #239). Every Module 2 behaviour is built and measured in PX4 SITL + Gazebo or on recorded video first; the cage runs only what needs real flight.
> - Status `active`: approved by the team (2026-12-15). Draft REQ IDs are in [[Requirements]] (REQ-SEN-002 onwards, §2).
> - **Use case: highway maintenance inspection** (team, accepted by the facilitators, 2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]). The drone camera's detector flags anything on the road that should not be there: normal is a good road with no debris, no accident, no car stopped on the side. Detection uses both a model trained on known classes and anomaly detection against the normal road. **No gestures in Module 2**; the ground nodes are changed as the inspection needs.
> - **Second use case: follow and record** (team, 2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1, D10). The drone follows a person and records them, with a person detector on the same drone video. Its work by week is in §4 (approved by the team, 2026-12-15): person detector and follow limits in weeks 3–4, follow mode in SITL in weeks 5–6, the measured SITL runs in week 7.
> - Cut order if late: the cage follow flight, the cage sweep (keep both SITL runs), polish. **Never cut safety, failsafe or CI.**

---

## 1. Assumptions

| Item | Value |
|---|---|
| Rhythm | 5 days/week, about 8 h/day per person, as in [[Study Plan v2]] §1 |
| Team | 4 people. Track A owner BrunoBMFT (also the safety pilot), Track D owner Dot99. B, C and E have no fixed owner ([[Team Tracks]] §1) |
| Hardware | As in Module 1 ([[Hardware Inventory]]): one flying unit with the MTF-02P on UART1 and the ESP on UART4, analog camera (Ratel 2) → VT5804 VTX → MS210x USB grabber on the ground, ground laptop, HIL Pi 4 bench |
| Target accelerator | The ground laptop GPU (facilitators, 2026-12-14, #303) |
| Not known yet | The cage delivery date (#239; expected 2026-12-15). The portability partner team and platform: the team chooses, by 2027-01-22 (#325, [[Open Questions]] §2 Module 2) |
| Flight | Only in the netted cage, once it is set up (#239). Until then props off on the bench ([[Safety Rules]] #1, #21) |
| Safety | [[Safety Rules]] apply to every session. Perception never arms (#5). The radio and the safety pilot always win over code |

### 1.1 Sprints

Module 2 has 8 working weeks in four sprints (team sprint calendar, 2026-12-14): planning on Monday, demo and retro on Friday. The Christmas break (2026-12-21 to 2027-01-03) falls inside Sprint 5; the Carnival break (2027-02-08 to 2027-02-12) is between Sprints 7 and 8 (program README).

| Sprint | Dates | Working weeks | Demo and retro | Weeks of this plan |
|---|---|---|---|---|
| 5 | 2026-12-14 to 2027-01-08 | 2 (Christmas break 2026-12-21 to 2027-01-03 inside it) | 2027-01-08 | weeks 1–2 |
| 6 | 2027-01-11 to 2027-01-22 | 2 | 2027-01-22 | weeks 3–4 |
| 7 | 2027-01-25 to 2027-02-05 | 2 | 2027-02-05 | weeks 5–6 |
| break | 2027-02-08 to 2027-02-12 | 0 | n/a | Carnival |
| 8 | 2027-02-15 to 2027-02-26 | 2 | 2027-02-26 (Module 2 delivery) | weeks 7–8 |
| Module 3 | from 2027-03-01 (Sprint 9) | n/a | n/a | [[Roadmap to April 2027]] §5 |

---

## 2. What Module 2 asks for (seame-2.0)

**Goal of the module:** an accelerated model runs on our hardware at the target frame rate and drives behaviour, with a published latency and power budget. Every stage gets a timestamp; the first-to-last difference is the end-to-end latency, and we publish it.

**Drone in the reference architecture:** the 5.8 GHz video reaches the ground as a webcam (our MS210x grabber); a quantized detector or a VLM pipeline runs on the ground and outputs target coordinates. State estimation: optical flow plus IMU for velocity and position, and visual-inertial odometry (VIO) from the camera for 3D GPS-denied localization. Targets become setpoints through the Module 1 flight interface; the loop latency includes the video link and the Wi-Fi uplink.

### 2.1 Deliverables and evidence

| # | Deliverable (seame-2.0) | Our evidence | Track | Due | Requirement |
|---|---|---|---|---|---|
| D1 | Calibration report | Drone camera intrinsics through the grabber, camera → body extrinsics, IMU parameters, time offset video ↔ FC telemetry; the procedure and scripts in the repo | E (+B for the FC data) | draft 2027-01-15, final 2027-02-19 | REQ-SEN-002, REQ-SEN-003, REQ-SYS-003 |
| D2 | Dataset and training pipeline | Versioned road dataset (normal road, and anomalies: debris, accidents, cars stopped on the side; sources to investigate, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §4), reproducible training script, model card for the road detector | E | 2027-01-29 | REQ-SW-009 |
| D3 | Quantized model | Accuracy before and after INT8, model size, frame rate on the target accelerator (the trained road detector and the anomaly model) | E (+D for the benchmark in CI) | 2027-02-05 | REQ-SW-008 |
| D4 | Latency and power budget | Timestamp per stage (camera → VTX → grabber → inference → mission → controller → `flight_interface` → Wi-Fi → ESP → FC), plotted from logs like the Module 1 real-time profile; power draw of the ground compute | D (+C for the ROS timestamps) | 2027-02-19 | REQ-SW-007, REQ-PWR-002, REQ-SYS-004 |
| D5 | Portability proof | The road detector's output used by a second hardware class through an adapter, differences documented (the gesture adapter is dropped, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]) | C | 2027-02-19 | REQ-SW-010 |
| D6 | Sprint demo and retrospective | 2027-01-08, 2027-01-22, 2027-02-05, 2027-02-26 | all | every sprint | n/a |
| D7 | Drone: 3D VIO in a GPS-denied space, drift reported | VIO in PX4 SITL + Gazebo against ground truth, then on real drone video (props off, or in the cage when it exists), drift per path length | E | SITL 2027-01-29, real 2027-02-19 | REQ-NAV-003, REQ-NAV-004 |
| D8 | Drone: detector or VLM pipeline on the video stream producing target coordinates | Road-anomaly detector on the grabber video ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]): trained classes and anomaly detection against the normal road, publishing timestamped detections with their coordinates in a named frame. Plus a person detector on the same video for follow and record ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1) | E + C | 2027-02-05 | REQ-SW-006, REQ-SW-011, REQ-SAF-025 |
| D9 | Drone: waypoint inspection sweep of a marked structure | `mission_node` sweep mode over waypoints along a road mock-up, in PX4 SITL first, then in the cage if the cage and a measured velocity on the drone exist (§5) | C (sweep), A (cage flight) | SITL 2027-02-05, cage 2027-02-26 | REQ-NAV-005, REQ-NAV-006, REQ-SAF-026 |
| D10 | Follow and record (second use case, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1) | `mission_node` follow mode: the person detector's output → velocity target, clamped to the flight-area bounds, hold when the person is lost; the ground PC records the video. In PX4 SITL first; in the cage only with the person outside the net or a stand-in ([[Safety Rules]] #18) | C (follow), E (detector), A (cage flight) | SITL 2027-02-19 | REQ-SW-011, REQ-NAV-007, REQ-SAF-025, REQ-SAF-027 |

Module 1 work that is still open moves here (§3). Release `v0.2.0` on `main` at the end ([[Roadmap to April 2027]] §2).

---

## 3. Carried over from Module 1

All four flight issues wait for the cage (#239, needs the facilitators). They are run as soon as it is set up, in this order, before any Module 2 cage flight:

| Issue | What | Track | Note |
|---|---|---|---|
| #239 | Flight cage delivered and set up, Safety Rules updated for the net | shared | Date not known. Blocks everything below |
| #134 | ANGLE hover and ALTHOLD on 2026.6.2 | A | First props-on flight in the cage |
| #201 | First MSP Override flight: mask 8, then mask 11 | A + B | After #134 |
| #240 | Position hold in the cage (REQ-NAV-002) and the cage part of the sim-to-real report (REQ-SYS-002) | shared | After #134; also checks the MTF-02P on the cage floor (REQ-SEN-001) and the flow gyro compensation (#239 comment) |
| #281 | Betaflight's stick → angle / rate curve measured in flight | E | After #134 |

Module 1 exit criteria still open ([[Study Plan v2]] §11): position hold in the cage (REQ-NAV-002) and the link-loss behaviour shown in flight (REQ-SAF-014). Both are #240 / #201 work.

---

## 4. Week by week

### 4.1 Week 1 · 14–18 Dec · Plan and set-up

| Track | Practice |
|---|---|
| All | Review this plan and the draft REQs. Read the seame-2.0 Module 2 README. Create the Sprint 5 and 6 issues from §4 with the issue forms. Ask the instructors the Module 2 questions in [[Open Questions]] §2 |
| A | Chase the cage date (#239); prepare the cage session plan for #134 → #201 → #240 so they run the first week the cage is there |
| B | Read which FC data the ground can get for VIO and the time offset: IMU and attitude over MSP through the ESP, at what rate, with which timestamps (no firmware change yet, a bench read). Today the link carries `STATE` at 25 Hz with attitude only, the ESP has one MSP request in flight (about 87 requests/s in total with the FC at 500 Hz) and Wi-Fi adds a 17–19 ms median round trip with jitter ([[Architecture Document]] §4); VIO usually needs IMU samples at hundreds of Hz with tight timestamps. **This bench read decides whether §5 option 3 is feasible; if the rate is too low, option 3 is dropped** |
| C | Design note for the detections topic (class or anomaly, coordinates, frame, timestamp, staleness), the sweep and follow modes in `mission_node`, and what changes in the ground nodes now that gestures are gone (#306) |
| D | CI place for perception: a package skeleton with one real test, so the job does not fail empty; how to store the dataset (versioned, not in Git if large) |
| E | Grab frames from the MS210x grabber on the ground in ROS 2 (a camera node), record a first bag of the drone video, props off. Investigate the training data for the road detector (public road datasets, captures of a road mock-up, the sim; [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §4) |

### 4.2 Week 2 · 4–8 Jan · Calibration and the velocity question · *Sprint 5 demo and retro Fri*

| Track | Practice |
|---|---|
| E | Calibrate the drone camera through the grabber (checkerboard, intrinsics, reprojection error). Start the road dataset from the week 1 investigation (capture script, labels, version tag) |
| B | Measure the video ↔ FC telemetry time offset on the bench (an LED or a tilt seen by both), props off |
| C | Perception node skeleton: subscribes to the camera, publishes target coordinates with a timestamp and a frame. Write the velocity-source options (§5) as a proposed ADR |
| D | Timestamp logging per stage, the plot script from the Module 1 real-time profile reused for D4 |
| A | Cage flights from §3 if the cage is there; otherwise props-off checks for them |
| All | **Decide the velocity source (§5) by 2027-01-08** at the Wednesday decision review |

**Demo:** the agreed plan, the first bag of the drone video, the design note, the camera calibration, the velocity-source decision.

### 4.3 Week 3 · 11–15 Jan · Road detector and VIO in SITL

| Track | Practice |
|---|---|
| E | VIO in PX4 SITL + Gazebo: add a camera to the simulated drone, run a VIO package on it, compare with Gazebo ground truth. Calibration report draft (D1) |
| C + E | First road detector on recorded video: anomaly detection against the normal-road reference, detections with coordinates out. Stale or missing detection → no detection (REQ-SAF-025) |
| C | `mission_node` sweep mode in SITL: a list of waypoints, hold at each, never outside the cage bounds (REQ-SAF-026) |
| E | Follow and record (D10): start the person detector spike (#314), at least two pretrained models compared on the recorded drone video |
| D | Tests for the perception node and the sweep mode in CI; coverage gate on the new packages (REQ-SW-003) |
| A | Cage flights from §3 if possible |

### 4.4 Week 4 · 18–22 Jan · Training pipeline · *Sprint 6 demo and retro Fri*

| Track | Practice |
|---|---|
| E | Train the road detector on the known classes (debris, accident, car stopped on the side): reproducible script, fixed seed, dataset hash, model card |
| C | Sweep in SITL along a road in Gazebo with anomalies placed on it; the detector flags them |
| E | Follow and record (D10): person detector chosen, and where the recordings are stored (#314) |
| A | Follow and record (D10): follow distance and speed limits, flight-area bounds and the cage setup within [[Safety Rules]] #18 decided (#315) |
| B | The FC data agreed in §5 reaches the ground at the needed rate (firmware or ground change, behind tests; a protocol change needs an ADR). Only if week 1 showed the rate is reachable: more IMU data needs a new message or new `STATE` fields (ADR) and an ESP firmware change |
| D | Dataset and model versioning in CI (the training script runs on a small subset; the model card is checked) |
| A | Cage flights from §3 if possible; props-off rehearsal of the sweep's takeover (SD) |

**Demo:** calibration draft, the detector on recorded video, VIO in SITL, the training pipeline, the person detector chosen (#314) and the follow limits (#315).

### 4.5 Week 5 · 25–29 Jan · VIO drift and the detector in the loop

| Track | Practice |
|---|---|
| E | VIO drift in SITL reported (REQ-NAV-003). VIO on recorded real drone video (props off, drone carried along a taped path) |
| E + C | Trained detector and anomaly detection combined in the perception node, each one switchable by a parameter |
| C | Sweep in SITL passes REQ-NAV-005 3 of 3 |
| C | After the sweep passes: start follow mode in `mission_node` (D10; may finish in week 6), unit tests first: person detection → velocity target with the #315 limits, hold when the person is lost or stale (REQ-SAF-025), clamped to the bounds (REQ-SAF-027) |
| E | Person detector in the perception node, publishing detections from the drone video (REQ-SW-011); a moving person (actor or stand-in) in the Gazebo world |
| D | First end-to-end latency plot (D4) in SITL and on recorded video |

### 4.6 Week 6 · 1–5 Feb · Quantization and integration · *Sprint 7 demo and retro Fri*

| Track | Practice |
|---|---|
| E | INT8 quantization: accuracy before and after, size, frame rate on the target accelerator (D3) |
| C + E | Road detector final on the drone video, both parts, and the person detector on the same video (D8) |
| C + E | Follow mode in SITL with the person detector in the loop (D10); the ground PC records the video (REQ-SW-011) |
| C | Portability adapter started with the partner team's platform (D5) |
| D | Power draw of the ground compute measured (REQ-PWR-002); benchmark job for the quantized model |
| A | If the cage and the velocity source exist: props-off then cage rehearsal of the sweep at low limits, pilot on SA and SD |

**Demo:** dataset + training pipeline (D2), VIO drift in SITL (D7 part 1), quantized model numbers, target coordinates from the drone video, sweep in SITL with the detector, follow mode in SITL with the person detector (D10).

*Carnival break 2027-02-08 to 2027-02-12.*

### 4.7 Week 7 · 15–19 Feb · Measured on the drone

| Track | Practice |
|---|---|
| E | VIO drift on the real drone (REQ-NAV-004). Calibration report final (D1) |
| C | Portability proof run and documented (D5) |
| C + E | Follow flight in SITL passes REQ-NAV-007 3 of 3, with the video recorded (D10) |
| D | Latency and power budget final (D4) |
| A + C | Cage sweep (REQ-NAV-006), only if the cage, the §3 flights and the velocity source are done |
| A + C | Cage follow flight (D10), only if the cage sweep's conditions are met and the #315 limits are recorded; the person outside the net or a stand-in ([[Safety Rules]] #18) |

### 4.8 Week 8 · 22–26 Feb · Module 2 delivery · *Sprint 8 demo and retro Fri*

- Final evidence for D1–D10, sprint demo and retrospective.
- Promote `dev` → `main` with a merge commit and tag **`v0.2.0`** ([[Dev Strategy]] §20).
- Update [[Roadmap to April 2027]] §5 and write the Module 3 plan (scenario, partner team, interface contract).

---

## 5. Open design question: the measured velocity on the real drone

`controller_node` flies only where `/estimate/velocity` is published ([[ADR-025 flight_interface Ground Node|ADR-025]] F1). In PX4 SITL the `px4` backend publishes it. On the real drone nothing does: since 2026-11-27 the controller is simulation-only and Betaflight Position Hold holds position with the MTF-02P (ADR-025 F29, [[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-24). The estimator once planned in #200 was re-scoped to an MTF-02P bench check (closed 2026-12-10). F29 named three conditions to lift F6: a ground velocity source, #254 merged (done) and #236 (done). **Only the velocity source is missing.**

The waypoint sweep (D9) needs a position on the real drone, so Module 2 has to answer this. Options:

| Option | What | For | Against |
|---|---|---|---|
| 1 | Keep F29: the sweep nudges Betaflight Position Hold with roll / pitch deflections for a time, no ground velocity loop | No new estimator; Betaflight does the hold | Waypoints are open loop; the sweep cannot correct position |
| 2 | Read Betaflight's own velocity / position estimate over MSP and publish it on `/estimate/velocity` | Same estimate Betaflight holds with | **2026.6.2 does not send it** (source checked 2026-12-15, #305, [[FC Data Bench Read]] §1): no MSP message carries the horizontal velocity or position. The only way out is `debug_mode = POSITION_NAV`, one axis, only while Position Hold runs. Only the vertical part is available (`MSP_ALTITUDE`: altitude and vertical speed) |
| 3 | VIO on the ground (drone video + FC IMU over Wi-Fi) publishes `/estimate/velocity` and the position | Is also deliverable D7 | Analog video and Wi-Fi add latency and noise; needs the time offset (REQ-SEN-003). The FC IMU may not reach the ground fast enough: today `STATE` is 25 Hz, attitude only; more needs a protocol change (ADR) and ESP firmware, and may still be too slow. The week-1 bench read (§4.1 B, plan in [[FC Data Bench Read]]) decides whether option 3 is feasible; if the rate is too low, option 3 is dropped. `MSP_RAW_IMU` gives a filtered gyro and an accelerometer behind a 25 Hz low-pass, and no MSP reply has an FC timestamp (2026-12-15, #305) |
| 4 | The MTF-02P flow and height forwarded to the ground over MSP, the ground estimates the velocity | The sensor already works on the FC | Betaflight forwards the flow only through `MSP_DEBUG` with `debug_mode = OPTICALFLOW` (2026-12-15, #305): one debug mode at a time, and a Betaflight config change. PR #320 forwards it at 10 Hz, enough to watch, not to fly on (the MTF-02P gives 50 Hz). The FC's USB hung with `MSP_DEBUG` at about 100 Hz (PR #320 CHANGELOG, 2026-12-03); the rate the ESP link can carry is measured in [[FC Data Bench Read]]. Duplicates Betaflight's estimator |

**Decide by 2027-01-08** (week 2). The answer is a new ADR or a dated update of ADR-025; until then the controller stays inactive on the drone, and any cage sweep waits for it.

---

## 6. Risks

| Risk | Effect | Response |
|---|---|---|
| The cage is late (#239) | No flight evidence for D7 (real), D9 (cage), and the Module 1 carry-over | Everything is built and measured in SITL and on recorded video first; real VIO drift measured props off with the drone carried along a taped path. Ask the instructors whether SITL evidence is accepted for the drone demos |
| Analog video is noisy and has latency | Poor calibration, VIO drift, slow detection loop | Measure it in D1 and D4 early (week 2); road anomalies on the mock-up big and high-contrast |
| No answer on the velocity source by 2027-01-08 | No closed-loop sweep on the drone | Fall back to option 1 for the cage; the SITL sweep still meets D9 |
| Portability needs another team's platform | D5 waits on a partner | The partner is the team's choice (#303): pick and ask one by 2027-01-22 (#325), a week before the adapter starts; a simulated car or arm as fallback, documented |
| No suitable training data for road anomalies | The trained part of D8 is weak | Investigate in week 1; anomaly detection needs only normal-road images, so it carries D8 if the trained part is late |
| Two use cases share tracks C and E in weeks 5–7 (sweep, follow, quantization, portability) | D9 or D10 is late | The sweep goes first, because seame-2.0 asks for it; the follow flight stays in SITL. Check at the Sprint 6 demo (2027-01-22), when the #314 and #315 results are in |
| The FC IMU rate through the ESP is too low for VIO | §5 option 3 is not feasible; real VIO (D7) uses the camera with a coarse IMU or none | Week-1 bench read (§4.1 B) settles it before the 2027-01-08 decision, which does not count on option 3 until then; VIO drift still measured in SITL and on recorded video |

---

## 7. Exit criteria for Module 2

- [ ] An accelerated model runs on the target hardware at the target frame rate and drives behaviour (D3, D8).
- [ ] Calibration report in the repo with the procedure (D1, REQ-SYS-003).
- [ ] Versioned dataset, reproducible training, model card (D2, REQ-SW-009).
- [ ] INT8 accuracy before and after, size and frame rate (D3, REQ-SW-008).
- [ ] Latency per stage and power draw published against the budget (D4, REQ-SW-007, REQ-PWR-002, REQ-SYS-004).
- [ ] Portability proof run and documented (D5, REQ-SW-010).
- [ ] VIO drift reported in SITL and on the real drone (D7, REQ-NAV-003, REQ-NAV-004).
- [ ] Road anomalies with their coordinates from the drone video (D8, REQ-SW-006).
- [ ] Waypoint inspection sweep in SITL; in the cage if the cage and the velocity source exist (D9, REQ-NAV-005, REQ-NAV-006).
- [ ] Follow flight in SITL with the video recorded; in the cage if the cage, the velocity source and the #315 limits exist (D10, REQ-SW-011, REQ-NAV-007, REQ-SAF-027).
- [ ] Velocity-source decision recorded (§5).
- [ ] Module 1 carry-over flown or rescheduled with a reason (§3).
- [ ] CI green with the coverage gates on every new package; `v0.2.0` tagged.

Requirement IDs are listed in [[Requirements]]. See also [[Weekly Rituals]].

## 8. Glossary

| Term | Meaning |
| --- | --- |
| **VIO** | Visual-inertial odometry: position and velocity estimated from camera images and an IMU together. |
| **Drift** | How far an estimate moves away from the truth over time or distance; here reported as end-point error per path length. |
| **Ground truth** | Gazebo's own position of the model, not an estimate of it; SITL tests judge on it. |
| **Intrinsics** | Camera parameters (focal length, centre, lens distortion) found by calibration. |
| **Extrinsics** | The position and rotation of the camera relative to the drone's body frame. |
| **Time offset** | The delay between when a video frame and an FC measurement of the same moment reach the ground. |
| **INT8 quantization** | Storing a model's weights and activations as 8-bit integers to run faster on an accelerator; accuracy is measured before and after. |
| **Model card** | A short document of a trained model: data, training, accuracy, limits. |
| **Detector** | A program that finds objects in an image and gives their position; here what should not be on the road. |
| **Anomaly detection** | Flagging what differs from the normal road, without a class for every possible object. |
| **VLM** | Vision-language model: a model that answers questions about an image in text. |
| **Accelerator** | Hardware that runs neural networks fast: a GPU or a Hailo chip. |
| **Hailo** | An AI accelerator chip, available as an add-on board for the Raspberry Pi 5. |
| **Portability proof** | The same perception pipeline used on a second hardware class (car, arm or humanoid). |
| **Inspection sweep** | A flight through a list of waypoints along a road (mock-up or sim), looking at it with the camera. |
| **Waypoint** | A target position the drone flies to and holds. |
| **Measured velocity** | The velocity the drone really has, on `/estimate/velocity`: from PX4 in the simulation; on the real drone nothing publishes it yet (§5). |
| **MS210x** | The USB video grabber that turns the 5.8 GHz analog video into a webcam on the ground. |
| **MTF-02P** | MicoAir module with a ToF rangefinder and an optical-flow sensor in one, on FC UART1 ([[ADR-016 Flow Sensor Path\|ADR-016]]). |
| **Position Hold** | Betaflight mode that holds position with the flow sensor; holds position in the cage (REQ-NAV-002). |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
| **PX4** | An open-source flight-control stack, used here only in simulation (PX4 SITL + Gazebo). |
| **Cage** | The netted flight cage the facilitators are buying (#239). No props-on flight outside it ([[Safety Rules]] #21). |
| **Props off** | Propellers physically removed. Required for every bench test ([[Safety Rules]] #1). |
| **Safety pilot** | The trained person at the cage with the RadioMaster and line of sight. The radio always wins over code. |
| **Sprint** | An iteration of the board. Module 2: Sprint 5 to Sprint 8 (§1.1); Module 3 starts with Sprint 9. |
| **Track (A–E)** | The five ownership areas: A flight-safety, B embedded-link, C ground-ros2, D ci-test, E sim-gestures ([[Team Tracks]]). |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **CI** | Continuous Integration: automated validation of proposed changes. |
| **FC** | Flight Controller: the OddityRC F7 AIO running Betaflight 2026.6.2. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
