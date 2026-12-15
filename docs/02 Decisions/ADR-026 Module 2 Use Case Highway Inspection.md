---
title: ADR-026 — Module 2 Use Case: Highway Maintenance Inspection
type: adr
status: accepted
date: 2026-12-14
updated: 2026-12-14
project: SEA autonomous drone
aliases:
  - D26
  - Highway Inspection
  - Follow and Record
tags:
  - adr
  - perception
  - module-2
---

# ADR-026 — Module 2 Use Case: Highway Maintenance Inspection

> [!success] Status: ACCEPTED
> - Highway inspection (§2): team, 2026-12-14; accepted by the facilitators, 2026-12-14.
> - **Update 2026-12-14**, follow and record as a second use case (§2.1): decided by the team, then accepted by the facilitators the same day (#303). Both use cases should be in the `v0.2.0` demo if possible.
>
> Still open: the training data, the detections' topic and message, what flies the drone instead of gestures, and for follow and record the person detector, the follow distance and speed limits, and where the recording is stored (§4).

## 1. Context

- Module 2 (14 Dec 2026 – 26 Feb 2027) asks for perception and edge inference ([[Roadmap to April 2027]] §4, [[Study Plan v3]] §2).
- The plan already had a **detector on the drone's video** producing target coordinates for an "inspection-sweep" milestone, but the target was a placeholder ("a marker or object").
- The drone's camera is analog: Ratel 2 → VT5804 VTX → MS210x USB grabber on the ground PC ([[2.5 Drone]], [[Hardware Inventory]]). There is no companion computer on the drone, so inference runs on the ground ([[ADR-016 Flow Sensor Path|ADR-016]]).
- Gestures come from the ground webcam, not the drone's camera ([[ADR-015 Gesture Input Source|ADR-015]]).

## 2. Decision

The Module 2 application is **highway maintenance inspection**. The drone flies over a road and a computer-vision detector on the ground, fed by the drone's camera, flags **anything on the road that should not be there or that looks different from normal**.

- **Normal** is a road in good condition: no debris, no accident, no car stopped on the side. Anything else is reported.
- **Both approaches** (team, 2026-12-14): a detector trained on known classes (debris, crashed or stopped vehicles) **and** anomaly detection against the normal road, which catches what has no class.
- The detector replaces the placeholder target of the inspection sweep. Its output is the detection and where it is (image coordinates, later a position in a shared frame). The detector never arms, disarms or overrides the pilot.
- **No gestures in Module 2** (team, 2026-12-14). The Module 2 gesture work (trained classifier, car / arm adapter, [[00 Gesture Pipeline|Gesture Pipeline]] §8) is dropped. The seame-2.0 portability proof stays, with the detector's output instead of `/gesture/intent` ([[Study Plan v3]] D5). The existing ground nodes (`gesture_node`, `intent_node`, `mission_node`, `controller_node`, `flight_interface`) are changed as the inspection needs; [[ADR-025 flight_interface Ground Node|ADR-025]]'s safety rules still apply to whatever commands `flight_interface`.

### 2.1 Update 2026-12-14: two use cases, follow-and-record kept (team, #243)

The text above made highway inspection **the** Module 2 application. On 2026-12-14, after that decision, the team decided to keep the original use case as a **second use case**, next to highway inspection:

- **Follow and record:** the drone follows a person and records them on video. A person detector on the ground, fed by the drone's camera (the same grabber video as the road detector), gives where the person is in the image. The ground nodes turn that into a velocity target, so the drone keeps the person in view. The ground PC records the video.
- **Highway inspection** stays as decided in §2.
- Both use cases share the drone-video pipeline (grabber → camera node → detector → detections topic). They differ in the model (person or road anomalies) and in what flies the drone (following the person or a sweep along the road).
- **Still no gestures in Module 2.** Following uses the drone camera's person detection, not the webcam gestures.
- Same rules as §2: the detector never arms, disarms or overrides the pilot, and [[ADR-025 flight_interface Ground Node|ADR-025]]'s safety rules apply to the follow commands. A stale or lost detection means no target: the drone holds, it does not search.
- **Flight-area bounds:** the follow velocity target is clamped to the configured flight-area bounds. At a bound the drone holds; it never flies on towards the person (who stands outside the cage net, §3). Draft REQ-SAF-027 in [[Requirements]].
- Open: the follow distance and speed limits (§4). Both use cases should be in the `v0.2.0` demo if possible (facilitators, 2026-12-14, #303).

## 3. Consequences

> [!danger] Safety
> Flights stay in the cage under [[Safety Rules]]. No flight over a real road. Tests and demos use a road mock-up in the cage, recorded video or the simulation.
>
> **Follow and record (update 2026-12-14):** [[Safety Rules]] #18 is binding: everyone except the pilot stays outside the flight area while the drone is armed. The followed person stays outside the cage net, or the target is a stand-in (a person on recorded video, a moved picture or the simulation). Any exception needs a dated update of [[Safety Rules]] first.

- Module 2 deliverable `v0.2.0` is the **road-anomaly detector** and the inspection flight, no gesture model ([[Roadmap to April 2027]] §2). *Update 2026-12-14:* plus the follow-and-record flight with its person detector (§2.1); how the work is split between the two is open (§4). *Update 2026-12-15:* the work by week is approved by the team ([[Study Plan v3]] §4).
- The detector runs on the ground PC on the grabber's video, so its latency includes the analog video link. That is acceptable: it reports, it does not control.
- Module 3: the drone publishing road anomalies in a shared frame fits scenario A (Drone + Car) ([[Roadmap to April 2027]] §5). Not decided here.

## 4. Still open

Tracked in [[Open Questions]] §2 "Module 2: highway inspection".

- Training data: to investigate (drone camera recordings of the mock-up, the sim, public road datasets), and the model's edge budget (latency, INT8).
- What flies the drone over the road now that gestures are gone (for example a scripted sweep in `mission_node`), and which node changes how.
- The ROS 2 topic and message for detections (one message for both use cases?). The requirements are drafted in [[Requirements]]: REQ-SW-006 (detections out), REQ-SAF-025 (perception never arms; stale detection → no target), REQ-SAF-026 (sweep stays inside the bounds).
- Follow and record (update 2026-12-14): person detector (pretrained or trained, #314), follow distance and speed limits (#315), and where the recording is stored. Both use cases in the `v0.2.0` demo if possible (facilitators, 2026-12-14, #303). Draft requirements in [[Requirements]]: REQ-SW-011 (person detections out), REQ-NAV-007 (follow flight in SITL), REQ-SAF-027 (follow stays inside the bounds); REQ-SAF-025 applies to both use cases.

Decided on 2026-12-14 (answers to the first version of this list): the facilitators accept the use case; both approaches; "normal" as in §2.

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Anomaly detection** | Flagging what differs from a learned or recorded "normal", without a class for every possible object. |
| **Detector** | The ground program that finds objects or anomalies in the drone's camera image. |
| **Edge inference** | Running a trained model near the sensor, with limited compute, instead of in the cloud. |
| **Flight-area bounds** | The configured box the drone must stay inside (the cage); a target outside it makes the drone hold. |
| **Follow and record** | The second Module 2 use case: the drone keeps a person in its camera view, following them, and the ground PC records the video. |
| **INT8** | 8-bit integer model weights: smaller and faster than 32-bit float, at some cost in accuracy. |
| **MS210x** | The USB video grabber that turns the drone's analog video into a webcam-like device on the ground PC. |
| **Person detector** | The ground model that finds a person in the drone's camera image, for follow and record. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **Shared frame** | A coordinate frame that several robots agree on, so one can use positions another reports. |
