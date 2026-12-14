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
    Calibration, dataset, marker detector :2026-12-14, 2027-01-15
    VIO, sweep in SITL, trained classifier :2027-01-18, 2027-02-05
    Quantization, budgets, cage evidence  :2027-02-15, 2027-02-26
    Multi-agent scenario + security       :2027-03-01, 2027-04-30
```

Breaks: Christmas 21 Dec – 3 Jan, Carnival 8–12 Feb, Easter 22–26 Mar.

Module 2 sprints (2026-12-14): Sprint 5 2026-12-14 to 2026-12-20, Sprint 6 from 2027-01-04, Sprint 7 from 2027-01-18, Sprint 8 from 2027-02-01 (Carnival in its second week), Sprint 9 2027-02-15 to 2027-02-26 ([[Study Plan v3]] §1.1).

## 2. Milestones and versions

Versions follow [[Dev_Strategy]] §20 (tags on `main`):

| Version | When | Content |
|---|---|---|
| `v0.1.0` | 2026-12-11 | Module 1: link, failsafe, position hold, CI+HIL |
| `v0.2.0` | 2027-02-26 | Module 2: calibration, trained and quantized gesture model, detector with target coordinates, VIO drift, inspection sweep, latency and power budget |
| `v0.3.0` | 2027-04-30 | Module 3: multi-agent scenario, signed OTA |

## 3. Module 1 (19 Oct – 11 Dec)

See [[Study Plan v2]]. Delivered 2026-12-11 (`v0.1.0`); the cage flights (#134, #201, #240, #281) wait for the cage (#239) and move to Module 2 ([[Study Plan v3]] §3).

## 4. Module 2 (14 Dec – 26 Feb) · Perception, Edge AI

The plan by week and track, the deliverables with owners and due dates, and the open velocity-source question are in [[Study Plan v3]] (2026-12-14, #243). The drone evidence from seame-2.0: 3D VIO in a GPS-denied space with the drift reported, a detector or VLM pipeline on the video stream producing target coordinates, and a waypoint inspection sweep of a marked structure. The original outline:


- **Gestures as edge inference** (accepted by instructors). Grow [[02 Gesture Node|Gesture Recognition Program]] from rule-based static gestures to a **trained classifier on hand landmarks**: versioned dataset, reproducible training, model card, INT8 accuracy before/after, latency and power budget.
- Drone camera (MS210x grabber) **detector producing target coordinates** (e.g., a marker or object) for the inspection-sweep milestone.
- **Portability proof:** run the gesture pipeline (`intent_node` and an adapter) on a second hardware class (e.g., command the car's `cmd_vel` or the arm). See [[00 Gesture Pipeline|Gesture Pipeline]].
- Calibration report (camera intrinsics, time offsets). VIO experiments.

## 5. Module 3 (1 Mar – 30 Apr) · Multi-agent

- Likely scenario **A (Drone + Car)** or **E (Drone + Humanoid)**: the drone publishes target coordinates in a shared frame.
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
