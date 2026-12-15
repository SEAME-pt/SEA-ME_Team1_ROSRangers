---
title: Gesture Node (webcam + OpenCV + MediaPipe Holistic → /gesture/raw)
type: architecture
status: draft
date: 2026-10-20
project: SEA autonomous drone
tags:
  - gestures
  - ros2
  - python/mediapipe
aliases:
  - gesture_node
  - Gesture Recognition Program
  - Hand gestures
---

# 📷 Gesture Node: webcam → `/gesture/raw`

`gesture_node` is the eyes of the ground system. It reads the webcam, finds the operator's body and hands with **MediaPipe Holistic**, and publishes the name of the pose of each raised hand, such as `L:NONE+R:INDEX_UP`, on `/gesture/raw`. It only reports what it sees; deciding what the operator wants is `intent_node`'s job ([[03 Intent Node]]).

> [!WARNING] Status: DRAFT
> Running MediaPipe inside a ROS 2 node changes a consequence of [[ADR-018 Ground OS and ROS 2|ADR-018]]; the ADR that amends it is still needed (§9).

---

## 📍 1. Where it sits

```mermaid
flowchart LR
  W[Webcam] --> G["<b>gesture_node</b><br/>OpenCV + MediaPipe Holistic"]
  G -->|"/gesture/raw<br/>JSON, ~10 Hz"| I["intent_node"]
```

| | |
| :--- | :--- |
| **Input** | webcam frames (camera 0) |
| **Output** | `/gesture/raw`: one gesture name, or `null`, ~10 Hz (§6) |
| **Safety logic** | none: filtering is `intent_node`'s job |
| **Package / image** | `drone/ground/src/gesture/gesture_node/`, image `rosrangers/gesture:jazzy` |

---

## ❓ 2. Why this node

It turns the camera picture into a plain name, so no other node deals with images. As a ROS 2 topic, the name can be read, recorded and faked, which is how `intent_node` is tested without a camera. It reads the camera itself, so frames never leave the process. If MediaPipe crashes, only this node stops; `intent_node` notices the silence and falls back to `NEUTRAL`.

---

## 📌 3. MediaPipe Holistic

**OpenCV** reads the frames and shows the "Gestures" window. **MediaPipe Holistic** finds the **body pose** (shoulders, elbows, wrists, ...) and the **21 landmarks of each hand**, each labelled left or right. MediaPipe only gives points; our code decides which hands count and what pose they show. `mediapipe` is pinned to `0.10.21`: newer versions removed the API this code uses (§9).

### 3.1 Why Holistic

Holistic ties each hand to its side and its arm. That gives a stable left-then-right name, makes two-hand gestures possible (§5), and lets the node ignore lowered arms (§3.2). The cost: about 14.5 FPS at 640×480 on the ground laptop (at least 10 is needed), and the camera must see the operator's shoulders and elbows.

### 3.2 Only raised arms count

A hand counts only when its **wrist is above its elbow**. A lowered hand is `NONE` in the name; with both arms down the gesture is `null`, which `intent_node` turns into `NEUTRAL` (zero velocity).

---

## 🔄 4. How it works

For each frame (`gestures.py` for the loop, `hand_processing.py` for the rest):

1. Detect the pose and both hands with Holistic.
2. Keep the raised hands only (§3.2).
3. Name each hand from which fingers are extended and where they point (angle at the finger joints, 45° direction sectors; thresholds at the top of `hand_processing.py`).
4. Combine both names, left first: `L:<left>+R:<right>`.
5. Publish at once when the name changes, otherwise every 0.1 s, and draw the "Gestures" window (shown mirrored).

---

## 🏷️ 5. Gesture vocabulary

Left and right are the **operator's**. Commands use **one raised hand**; only engage and lock use both. The full table of names → intents is `GESTURE_TO_INTENT` in `intent_node` ([[03 Intent Node|03]] §5); the speeds are in [[04 Mission Node|04]] §5.2.

| Gesture (right hand shown) | Intent | Meaning |
| :--- | :--- | :--- |
| both open hands, fingers up | `ENGAGE` | gestures start moving the drone; must be a new gesture (hands down first) |
| both fists, held about 1 s | `LOCK_TOGGLE` | lock: zero velocity and ignore all else, until both fists again |
| index up / index down | `CLIMB_UP` / `DESCEND_ONLY` | climb / descend, only when the ground owns throttle (mask 15) |
| index + middle across the body | `MOVE_FORWARD` | move forward |
| four fingers across the body | `MOVE_BACKWARD` | move backward |
| thumb out to the right / index pointing left | `MOVE_RIGHT` / `MOVE_LEFT` | move sideways |
| thumb + index up / thumb + index pointing left | `YAW_RIGHT` / `YAW_LEFT` | turn |

The left hand makes the mirror image of each pose. Up, down, forward and backward stay the same; for moving and yawing the mirror image gives the other side (left index pointing right = `MOVE_RIGHT`, left thumb out to the left = `MOVE_LEFT`). Anything else (arms down, one fist, unknown poses) is `NEUTRAL`: zero velocity, **never** "continue the last command".

---

## 📤 6. Output: `/gesture/raw`

`std_msgs/String` holding JSON:

```json
{"gesture": "L:NONE+R:INDEX_UP", "t": 1792483200.12, "xy": null}
```

`gesture` is the combined name or `null`; `t` is the sender's time (information only); `xy` is always `null` for now. The message repeats every 0.1 s as a **keep-alive**: silence means the node stopped, which `intent_node` treats as "recogniser gone".

---

## 📁 7. Code

| File (`gesture_node/gesture_node/`) | Does |
| :--- | :--- |
| `gesture_node.py` | the ROS 2 node; parameter `raw_topic` (default `/gesture/raw`) |
| `gestures.py` | camera loop and window |
| `hand_processing.py` | Holistic, raised-arm check, finger logic, names, thresholds |
| `gesture_sender.py` | keep-alive and publishing |

Tests in `test/` (`fake_camera.py` replaces the webcam) and `drone/tests/ros/` ([[01 ROS2 Nodes Installation|01]] §6).

---

## ▶️ 8. Run and test by hand

`make` starts it with the chain; alone: `docker compose up --build gesture` ([[01 ROS2 Nodes Installation|01]] §4). Stand back so the window shows your shoulders and elbows, and echo `/gesture/raw` ([[01 ROS2 Nodes Installation|01]] §5).

**Pass:** names that match your raised hands, `null` with both arms down, about 10 Hz.

| Symptom | Fix |
| :--- | :--- |
| `null` with a hand up | step back until shoulders and elbows are in view; forearm above the elbow |
| one hand shows `NONE` | that wrist is below its elbow |
| name flickers, thumb wrong | hold the pose more clearly; thumb detection is the least reliable part |
| under 10 Hz | close heavy programs, or set `model_complexity=0` in `hand_processing.py` |
| `Cannot open camera 0` | close other camera apps |

To add a gesture: read its name on `/gesture/raw`, add it to `GESTURE_TO_INTENT` in `intent_node`, and agree the meaning with the team.

---

## ❓ 9. Limitations and open points

- One person, static poses only; the arm check only compares heights. The node needs a display for its window.
- [ ] ADR that amends [[ADR-018 Ground OS and ROS 2|ADR-018]] (recogniser inside a ROS 2 node).
- [ ] Port to MediaPipe's Tasks API before moving past `mediapipe==0.10.21`.
- [ ] First full run with the webcam, `intent_node` and `mission_node`, recorded.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Holistic** | MediaPipe Holistic: one model for the body pose and both hands, each hand labelled left or right. |
| **JSON** | A text format for structured data, used inside the messages. |
| **Keep-alive** | A periodic repeat that proves the sender is still running. |
| **Landmark** | One tracked point: 21 on each hand, 33 on the body. |
| **MediaPipe** | A Google framework that detects the body pose and hands. |
| **OpenCV** | A computer-vision library used to read the webcam and draw the window. |
| **Tasks API** | MediaPipe's newer API that replaces the removed `mp.solutions`. |
| **Topic** | A named channel on which ROS 2 nodes publish and subscribe to messages. |
