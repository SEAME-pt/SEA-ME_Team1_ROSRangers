---
title: ADR-026 — Module 2 Use Case: Highway Maintenance Inspection
type: adr
status: accepted
date: 2026-12-14
updated: 2026-12-17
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
> - **Update 2026-12-15**, the trained classes (§2.2): Dot99, 2026-12-15 (#309); the team confirms it by approving the PR.
>
> Still open: the final list of training data sources, the detections' topic and message, what flies the drone instead of gestures, and for follow and record the person detector, the follow distance and speed limits, and where the recording is stored (§4).

## 1. Context

- Module 2 (14 Dec 2026 – 26 Feb 2027) asks for perception and edge inference ([[Roadmap to April 2027]] §4, [[Study Plan v3]] §2).
- The plan already had a **detector on the drone's video** producing target coordinates for an "inspection-sweep" milestone, but the target was a placeholder ("a marker or object").
- The drone's camera is analog: Ratel 2 → VT5804 VTX → MS210x USB grabber on the ground PC ([[2.5 Drone]], [[Hardware Inventory]]). There is no companion computer on the drone, so inference runs on the ground ([[ADR-016 Flow Sensor Path|ADR-016]]).
- Gestures come from the ground webcam, not the drone's camera ([[ADR-015 Gesture Input Source|ADR-015]]).

## 2. Decision

The Module 2 application is **highway maintenance inspection**. The drone flies over a road and a computer-vision detector on the ground, fed by the drone's camera, flags **anything on the road that should not be there or that looks different from normal**.

- **Normal** is a road in good condition: no debris, no accident, no car stopped on the side. Anything else is reported.
- **Both approaches** (team, 2026-12-14): a detector trained on known classes (~~debris, crashed or stopped vehicles~~ crack, pothole, vehicle, debris: update 2026-12-15, §2.2) **and** anomaly detection against the normal road, which catches what has no class.
- The detector replaces the placeholder target of the inspection sweep. Its output is the detection and where it is (image coordinates, later a position in a shared frame). The detector never arms, disarms or overrides the pilot.
- **No gestures in Module 2** (team, 2026-12-14). The Module 2 gesture work (trained classifier, car / arm adapter, [[00 Node Overview|Node Overview]] §5) is dropped. The seame-2.0 portability proof stays, with the detector's output instead of `/gesture/intent` ([[Study Plan v3]] D5). The existing ground nodes (`gesture_node`, `intent_node`, `mission_node`, `controller_node`, `flight_interface`) are changed as the inspection needs; [[ADR-025 flight_interface Ground Node|ADR-025]]'s safety rules still apply to whatever commands `flight_interface`.

### 2.1 Update 2026-12-14: two use cases, follow-and-record kept (team, #243)

The text above made highway inspection **the** Module 2 application. On 2026-12-14, after that decision, the team decided to keep the original use case as a **second use case**, next to highway inspection:

- **Follow and record:** the drone follows a person and records them on video. A person detector on the ground, fed by the drone's camera (the same grabber video as the road detector), gives where the person is in the image. The ground nodes turn that into a velocity target, so the drone keeps the person in view. The ground PC records the video.
- **Highway inspection** stays as decided in §2.
- Both use cases share the drone-video pipeline (grabber → camera node → detector → detections topic). They differ in the model (person or road anomalies) and in what flies the drone (following the person or a sweep along the road).
- **Still no gestures in Module 2.** Following uses the drone camera's person detection, not the webcam gestures.
- Same rules as §2: the detector never arms, disarms or overrides the pilot, and [[ADR-025 flight_interface Ground Node|ADR-025]]'s safety rules apply to the follow commands. A stale or lost detection means no target: the drone holds, it does not search.
- **Flight-area bounds:** the follow velocity target is clamped to the configured flight-area bounds. At a bound the drone holds; it never flies on towards the person (who stands outside the cage net, §3). Draft REQ-SAF-027 in [[Requirements]].
- Open: the follow distance and speed limits (§4). Both use cases should be in the `v0.2.0` demo if possible (facilitators, 2026-12-14, #303).

### 2.2 Update 2026-12-15: trained classes and training data (Dot99, #309)

§2 named debris and crashed or stopped vehicles as the trained classes. That changes for two reasons: road damage (cracks, potholes) is what a maintenance inspection looks for and has public labelled data, and "crashed" or "stopped" is not something a detector can learn reliably from single images.

A thing is a trained class only if it looks consistent enough to learn, we can get labelled images of it, and its name changes what the maintenance team does.

| Thing | Handled by |
| --- | --- |
| `crack`, `pothole`, `vehicle`, `debris` | Trained classes. `debris` is one generic class |
| Stopped vehicle | Not built for `v0.2.0`: every vehicle on the mock-up stands still, so each `vehicle` detection is reported as an anomaly ("vehicle on the road", REQ-SW-006). With moving traffic this would report every car; then a rule on top of `vehicle` is needed: it stays in the same place on the road for a set time, with the drone's own movement removed |
| Accident | No class: reported as `vehicle`, `debris` or an anomaly |
| Animal, anything else | Anomaly detection |

Repaired road is not a fault, so `repair` is not a class.

**Cracks are a bonus** (proposed by Dot99, 2026-12-15; the team confirms it by approving the PR). `vehicle`, `pothole` and `debris` are what the `v0.2.0` demo must show. `crack` stays in the class list, but the demo does not depend on it: in our video a 2 cm crack is estimated at about 5 pixels wide at 1 m ahead and 3 at 2 m, which noise can hide. Mock-up cracks are therefore 3 to 5 cm wide. If a recording through the drone camera (#330) shows that even those are not visible, the class is dropped with a dated update.

**Training data.** The public dataset search is done; authors and licences to credit are in [[Dataset Credits]]. Sources (#309):

| Source | Licence | Proposed use |
| --- | --- | --- |
| Our own recordings of a road mock-up, through the drone camera | Ours | Core: the normal road (with shadows, reflections and mat joints), all four classes, and the whole test set, split by recording session |
| Gazebo renders of the mat track (spike 2026-12-15, #309) | Ours, with damage photos from IRD-Dataset (CC BY 4.0) | Pretraining and pipeline tests: labels are automatic, but the images are too clean to replace our recordings |
| [IRD-Dataset](https://doi.org/10.5281/zenodo.21370736) ([paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC13594960)): 4,352 images from a drone at 4 to 8 m, a dashcam and a phone, 401 of them undamaged road | CC BY 4.0 | **Main dataset**, for `crack` and `pothole`: low drone height, many angled views. First: label its cars and litter, remove 19 duplicate photos. The 1,184 phone images are not downloaded |
| [RoadDamageVision](https://data.mendeley.com/datasets/ypm4h4z25c): drone images from China and Spain, 7,647 labels, 3,566 of them potholes | CC BY 4.0 | More `pothole` examples. The China part is probably RDD2022's `China_Drone` set: do not add that set as well |
| [UAV-PDD2023](https://zenodo.org/records/8429208): 2,440 images, straight down, 30 m | CC BY 4.0 | Second choice for `crack` and `pothole`, if the first two are not enough |
| Earlier SEA:ME cohorts' lab track ([Team02-Dataset](https://github.com/SEAME-pt/Team02-Dataset), [Datasets](https://github.com/SEAME-pt/Datasets)): forward view from a model car | None stated in the repositories; the images were made in the SEA:ME lab, and the SEA:ME contracts make all images SEA:ME's property (Dot99, 2026-12-17) | Pretraining for lane and road |
| [UAVVaste](https://zenodo.org/records/8214061): 772 low-altitude drone images on grass, gravel and pavement, some of them angled, one class (rubbish), 3,718 labels | CC BY 4.0 | First choice for `debris`. Objects are small (about 17 px at 720 px wide): train on crops of the full-size images |
| [FOD-A](https://github.com/FOD-UNOmaha/FOD-data): objects on runways | MIT (repository) | `debris` on pavement, next to UAVVaste |
| [TRANSSET](https://doi.org/10.6084/m9.figshare.26082217): 4,704 highway images, 21,661 vehicles, camera at 45 to 75° | CC BY 4.0 | Extra `vehicle` images, its 8 types merged into one. First: drop at least 682 warped copies and thin out near-duplicates; only two places |
| AU-AIR ([paper](https://arxiv.org/abs/2001.11737)): traffic from 5 to 30 m | Not confirmed: listed elsewhere as CC BY 4.0, but the dataset's own page was offline on 2026-12-17 | Not used unless its page and licence can be checked again |
| [UAVDT](https://sites.google.com/view/grli-uavdt): about 80,000 video frames, front, side and top views | Research only | Backup for `vehicle` |
| [HighRPD](https://data.mendeley.com/datasets/sywswj7djj): 11,696 tiles, about 50 m | CC BY 4.0 | Not for now: no undamaged road, few potholes |
| [Université Laval](https://data.mendeley.com/datasets/csd32bm8zx/1): about 100 images with crack masks | CC BY 4.0 | Extra test images only: too small to train on |
| [HAIDA](https://github.com/LiaoSteve/HAIDA-Trash-Dataset-High-Resolution-Aerial-image): drone images of trash, made for marine trash detection | MIT (repository) | Backup for `debris`: size and labels not checked |
| [EAGLE](https://www.dlr.de/en/eoc/about-us/remote-sensing-technology-institute/photogrammetry-and-image-analysis/public-datasets/eagle) (vehicles at 5 to 45 cm per pixel), [URFD](https://github.com/zmaomia/URFD-Dataset) (street lamps, cameras, traffic lights) | Unclear, none stated | Not used: vehicles too small, no class of ours |

IRD-Dataset (drone and dashcam), UAVVaste and TRANSSET were downloaded and checked on 2026-12-15; the results are in #309. Each dataset labels only its own classes, so the missing labels must be added before they are combined. Train and test are split by place or recording, never at random. **Printed damage photos stay out of training:** a photo printed for the mock-up, and any duplicate of it, is removed from the public training data, and training and test recordings use different printouts (Gazebo renders never use a test printout). Otherwise the test would show the model damage it has already seen. Our own recordings are #339, the cleaning of the public datasets is #338.

**Mock-up** (from the Gazebo spike, sizes are estimates): damage printouts lighter than the original photos and cut around the damage, plus unlabelled printouts of undamaged asphalt, so that the model does not learn the paper; crack lines 3 to 5 cm thick (see "Cracks are a bonus"); no black debris on the dark mats.

**Camera angle** (measured 2026-12-15 on a table, props off, #309; the drone was assumed level). As found, the camera looked about 22° **up**: hovering at 1 m it would see no road closer than about 2.2 m. It tilts by hand, and at about 24° **down** it would see the road from about 0.5 m ahead, with the image centre at about 2.2 m; the prop guard hides anything closer. That is as far down as it goes (Dot99, 2026-12-16), so the road detector works with **about 24° down**. The camera is held only by friction: check its position before each recording or flight.

At that angle the camera looks forward and down, so angled datasets fit best; straight-down ones need a perspective change, or our video a warp to a top-down view. Not tested: whether the 3 to 5 cm mock-up cracks are visible in our video (#330). The estimate for a 3 cm crack is about 7 pixels wide at 1 m ahead and 5 at 2 m.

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

- Training data (update 2026-12-15, §2.2): the final source list, and whether mock-up cracks are visible in our video (#330). Also the model's edge budget (latency, INT8).
- What flies the drone over the road now that gestures are gone (for example a scripted sweep in `mission_node`), and which node changes how.
- The ROS 2 topic and message for detections (one message for both use cases?). The requirements are drafted in [[Requirements]]: REQ-SW-006 (detections out), REQ-SAF-025 (perception never arms; stale detection → no target), REQ-SAF-026 (sweep stays inside the bounds).
- Follow and record (update 2026-12-14): person detector (pretrained or trained, #314), follow distance and speed limits (#315), and where the recording is stored. Both use cases in the `v0.2.0` demo if possible (facilitators, 2026-12-14, #303). Draft requirements in [[Requirements]]: REQ-SW-011 (person detections out), REQ-NAV-007 (follow flight in SITL), REQ-SAF-027 (follow stays inside the bounds); REQ-SAF-025 applies to both use cases.

Decided on 2026-12-14 (answers to the first version of this list): the facilitators accept the use case; both approaches; "normal" as in §2.

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Anomaly detection** | Flagging what differs from a learned or recorded "normal", without a class for every possible object. |
| **Debris** | Any loose object on the road that should not be there; one class, whatever the object is. |
| **Detector** | The ground program that finds objects or anomalies in the drone's camera image. |
| **Edge inference** | Running a trained model near the sensor, with limited compute, instead of in the cloud. |
| **Flight-area bounds** | The configured box the drone must stay inside (the cage); a target outside it makes the drone hold. |
| **Follow and record** | The second Module 2 use case: the drone keeps a person in its camera view, following them, and the ground PC records the video. |
| **INT8** | 8-bit integer model weights: smaller and faster than 32-bit float, at some cost in accuracy. |
| **MS210x** | The USB video grabber that turns the drone's analog video into a webcam-like device on the ground PC. |
| **Person detector** | The ground model that finds a person in the drone's camera image, for follow and record. |
| **Pretraining** | Training first on a large related dataset, then finishing on our own images. |
| **Prop guard** | The plastic ring around the propellers; its front edge shows at the bottom of the camera image. |
| **ROS 2** | The second-generation Robot Operating System middleware used for robotics integration. |
| **Road mock-up** | A model road in the lab or the cage, used instead of a real road. |
| **Shared frame** | A coordinate frame that several robots agree on, so one can use positions another reports. |
| **Trained class** | A category the detector is taught to name from labelled images, such as `pothole`. |
