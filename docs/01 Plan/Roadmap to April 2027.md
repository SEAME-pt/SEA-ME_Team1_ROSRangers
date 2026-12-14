---
title: Roadmap to April 2027
type: plan
status: active
date: 2026-10-12
updated: 2026-12-14
project: SEA autonomous drone
tags:
  - plan
  - roadmap
---

# Roadmap to April 2027

Dates from the SEA:ME 3.0 program README, corrected with the real start date (**2026-10-07**). Teams stay on their platform through Module 2 and work **across platforms in Module 3**. That is where "another piece of hardware" naturally happens.

---

## 1. Timeline

```mermaid
gantt
    dateFormat  YYYY-MM-DD
    title SEA:ME drone roadmap
    section Program
    Sprint 0            :active, 2026-10-07, 2026-10-18
    Module 1            :m1, 2026-10-19, 2026-12-11
    Module 2            :m2, 2026-12-14, 2027-02-26
    Module 3            :m3, 2027-03-01, 2027-04-30
    section Drone
    Docs, decisions, setup               :2026-10-07, 2026-10-18
    Link, failsafe, CI+HIL, position hold :2026-10-19, 2026-12-11
    Calibration, road dataset, detector   :2026-12-14, 2027-01-15
    VIO in SITL, road sweep in SITL, trained detector :2027-01-18, 2027-01-29
    Quantization (INT8), integration      :2027-02-01, 2027-02-05
    VIO drift on the drone, budgets, cage evidence :2027-02-15, 2027-02-26
    Multi-agent scenario + security       :2027-03-01, 2027-04-30
```

Breaks: Christmas 21 Dec – 3 Jan, Carnival 8–12 Feb, Easter 22–26 Mar.

Sprints (team sprint calendar, 2026-12-14; planning Monday, retro Friday): Module 2: Sprint 5 2026-12-14 to 2027-01-08 (Christmas break inside it), Sprint 6 2027-01-11 to 2027-01-22, Sprint 7 2027-01-25 to 2027-02-05, Sprint 8 2027-02-15 to 2027-02-26 ([[Study Plan v3]] §1.1). Module 3: Sprint 9 2027-03-01 to 2027-03-12, Sprint 10 2027-03-15 to 2027-04-02 (Easter break inside it), Sprint 11 2027-04-05 to 2027-04-16, Sprint 12 2027-04-19 to 2027-04-30.

## 2. Milestones and versions

Versions follow [[Dev Strategy]] §20 (tags on `main`):

| Version | When | Content |
|---|---|---|
| `v0.1.0` | 2026-12-11 | Module 1: link, failsafe, position hold, CI+HIL |
| `v0.2.0` | 2027-02-26 | Module 2 (highway inspection and follow and record): calibration, trained and quantized road-anomaly detector, person detector and follow flight, VIO drift, inspection sweep along a road, latency and power budget. No gestures |
| `v0.3.0` | 2027-04-30 | Module 3: multi-agent scenario, signed OTA |

## 3. Module 1 (19 Oct – 11 Dec)

See [[Study Plan v2]]. Delivered 2026-12-11 (`v0.1.0`); the cage flights (#134, #201, #240, #281) wait for the cage (#239) and move to Module 2 ([[Study Plan v3]] §3).

## 4. Module 2 (14 Dec – 26 Feb) · Perception, Edge AI

The plan by week and track, the deliverables with owners and due dates, and the open velocity-source question are in [[Study Plan v3]] (2026-12-14, #243). The drone evidence from seame-2.0: 3D VIO in a GPS-denied space with the drift reported, a detector or VLM pipeline on the video stream producing target coordinates, and a waypoint inspection sweep of a marked structure.

- **Highway maintenance inspection** (team, accepted by the facilitators, 2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]): a detector on the drone camera's video (MS210x grabber) flags anything on the road that should not be there, with where it is. Normal = a good road with no debris, no accident, no car stopped on the side. Both a detector trained on known classes and anomaly detection against the normal road. The sweep flies along a road mock-up (cage) or a road in the sim. The training data is to investigate ([[Open Questions]] §2).
- **Follow and record** (team, 2026-12-14, [[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]] §2.1): the second use case, kept from the original plan. A person detector on the same drone video gives where the person is; the ground nodes keep them in view and the ground PC records the video. In the cage the followed person stays outside the net or is a stand-in ([[Safety Rules]] #18, binding).
- **No gestures in Module 2** (2026-12-14): the trained gesture classifier and the gesture car / arm adapter are dropped. The ground nodes are changed as the inspection needs. The portability proof uses the detector's output.
- Calibration report (camera intrinsics, time offsets). VIO.

## 5. Module 3 (1 Mar – 30 Apr) · Multi-agent

- Likely scenario **A (Drone + Car)** or **E (Drone + Humanoid)**: the drone publishes target coordinates in a shared frame (with ADR-026: the road anomalies it finds).
- Security package: threat model (`[[Drone Link Threat Model]]`, suggested), SROS 2, and a **signed OTA** update on the ESP (the ESP8266 core supports RSA-2048 signed updates), with a tampered one rejected. This resolves OD-23 in [[PC_to_ESP]].
- Interface contract with the partner team, enforced by contract tests in CI.

## 6. Glossary

| Term | Meaning |
| --- | --- |
| **CI** | Continuous Integration: automated validation of proposed changes. |
| **ESP8266** | The Wi-Fi microcontroller of the drone's ESP module (an ESP-12F). It bridges the ground PC to the FC over UART4. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **HIL** | Hardware-in-the-Loop: testing that connects real or emulated hardware to a simulator. |
| **Mermaid** | A text-based diagram syntax rendered by compatible Markdown tools. |
| **OTA** | Over-the-air update: flashing firmware through Wi-Fi instead of USB. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
