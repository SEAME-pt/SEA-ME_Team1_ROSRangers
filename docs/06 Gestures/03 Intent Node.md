---
title: Intent_node (gesture name → operator intent)
type: architecture
status: draft
date: 2026-10-21
project: SEA autonomous drone
tags:
  - gestures
  - ros2
  - safety
aliases:
  - intent_node
---

# 🖐️ Intent_node: gesture name → operator intent

`intent_node` decides what the operator wants. It turns the gesture names from `gesture_node` ([[02 Gesture Node]]) into an **intent** such as `MOVE_RIGHT`, passes a gesture on only once it is stable, and turns any silence into `NEUTRAL`. It knows nothing about drones: that is `mission_node`'s job ([[04 Mission Node]]).

---

## 📍 1. Why this node

```mermaid
flowchart LR
  R["gesture_node"] -->|"/gesture/raw<br/>JSON, ~10 Hz"| G["<b>intent_node</b>"]
  G -->|"/gesture/intent<br/>JSON, 20 Hz"| M["mission_node"]
```

- **It keeps noise away from the drone**: a gesture counts only after 5 packets in a row, and a gap never replays an old gesture.
- **It turns silence into `NEUTRAL`**: no hand, or no recogniser, never means "keep going".
- **It keeps the operator side apart from the drone side**, so each is reviewed and tested on its own.

---

## ⚙️ 2. How it works

Every packet from `/gesture/raw` updates the filter (§5). A 20 Hz timer publishes the current intent on `/gesture/intent`, even when nothing changes, so `mission_node` can tell when `intent_node` is dead. The rules are in `gesture_filter.py` (no ROS); `intent_node.py` is the ROS wrapper.

---

## 📥 3. Input: `/gesture/raw`

The JSON packets of [[02 Gesture Node|02]] §6. Only the `gesture` field is used: `null` and the no-hand names (`NO_HAND_TOKENS` in `gesture_filter.py`) mean "no hand"; packets that aren't JSON objects are ignored. Timeouts use this node's own clock.

`input_source` must be `topic`; every mode's parameter file sets it. The default `udp` is a legacy input that nothing sends to.

---

## 📤 4. Output: `/gesture/intent`

`std_msgs/String` at 20 Hz:

```json
{"intent":"MOVE_RIGHT","gesture":"L:NONE+R:THUMB_RIGHT","reason":"ok","t":1791976551.56,"xy":null}
```

`intent` is a mapped intent or `NEUTRAL`; `gesture` is the **accepted** gesture; `reason` says why (§5); `t` and `xy` are copied from the latest packet. Every fallback is `NEUTRAL`, and `mission_node` sends zero velocity in all of them.

---

## 🛡️ 5. Rules

**Gesture → intent:** the table `GESTURE_TO_INTENT` in `gesture_filter.py`, matched exactly (the vocabulary: [[02 Gesture Node|02]] §5). Anything else is `NEUTRAL` / `unmapped_gesture`.

| Situation | Intent / `reason` |
| :--- | :--- |
| nothing received yet | `NEUTRAL` / `no_packets_yet` |
| a new gesture, fewer than 5 packets in a row, none accepted before | `NEUTRAL` / `unconfirmed` |
| a new gesture, fewer than 5 packets in a row, another accepted before | the **old** intent / `ok` |
| a gesture seen 5 packets in a row | its intent / `ok` |
| hand gone > 0.3 s | `NEUTRAL` / `no_hand` |
| hand gone > 2 s | `NEUTRAL` / `no_hand_long` |
| no packets > 2 s (`gesture_node` stopped) | `NEUTRAL` / `no_packets` |

- A dropout under 0.3 s keeps the gesture, so one lost frame doesn't stop a movement. After a longer gap the old gesture is forgotten, never replayed.
- A two-hand gesture needs both hands in the same 5 packets. Dropping one hand never gives a command: what is left is unmapped.
- No gesture arms, disarms, touches the override switch or asks for a landing ([[Safety Rules]] #5).

---

## 🎚️ 6. Parameters

| Parameter | Default | Meaning |
| :--- | :--- | :--- |
| `input_source` | `udp` | `topic` reads `raw_topic`; `udp` is the legacy input (`udp_host` `127.0.0.1`, `udp_port` `5005`) |
| `raw_topic` / `intent_topic` | `/gesture/raw` / `/gesture/intent` | input and output topics |
| `stable_packets` | `5` | packets in a row to accept a gesture (at least 1) |
| `neutral_timeout_sec` | `0.3` | hand gone → `no_hand` |
| `stale_timeout_sec` | `2.0` | hand or packets gone → `no_hand_long` / `no_packets` (never below `neutral_timeout_sec`) |
| `publish_rate_hz` | `20.0` | output rate |

`stable_packets` and the timeouts are safety settings: agree changes with the team, and set them in the `intent_node` section of `ground_bringup`'s `config/<mode>.yaml`. An unknown `input_source` or a busy UDP port stops the node with exit code 1.

---

## 📁 7. Code

`drone/ground/src/intent/intent_node/`: `intent_node/gesture_filter.py` (the rules and `GESTURE_TO_INTENT`), `intent_node/intent_node.py` (the ROS wrapper), tests in `test/`.

---

## 🧪 8. Test by hand

Watch with the live table (`docker compose run --rm echo`, [[01 ROS2 Nodes Installation|01]] §4.6) or the `Intent ->` lines in `logs/intent/latest.log`.

**Without a camera:** `docker compose up --build intent`, then fake a gesture:

```bash
docker compose run --rm echo ros2 topic pub -r 10 /gesture/raw std_msgs/msg/String "{data: '{\"gesture\": \"L:INDEX_RIGHT+R:NONE\", \"t\": 0, \"xy\": null}'}"
```

Pass: `MOVE_RIGHT` / `ok` after about 1 s; after Ctrl+C, `NEUTRAL` (`no_hand`, then `no_packets`).

**With the camera:** start `gesture` and `intent`; each gesture of [[02 Gesture Node|02]] §5 shows its intent within about 0.5 s. Then the safety checks:

| Do | Expected intent |
| :--- | :--- |
| a motion gesture, lower the arm 1 s, show both fists | `NEUTRAL`, then `LOCK_TOGGLE`; **never** the old motion again |
| drop one hand from both fists or both open hands | `NEUTRAL` / `unmapped_gesture` |
| both arms down 3 s | `NEUTRAL` (`no_hand`, then `no_hand_long`) |
| stop `gesture` while holding a gesture | `NEUTRAL` within 0.3 s |

Anything else is a safety bug: report it with the Bug form. Record each session with the Test session form, with `logs/gesture/latest.log` and `logs/intent/latest.log` attached.

---

## 🔖 9. Requirement IDs

Registered in [[Requirements]]. Checked in `test_gesture_filter.py` and `test_intent_node_ros.py`.

| ID | Requirement |
|---|---|
| **REQ-SAF-019** | `intent_node` shall never relay a stale gesture: with the hand gone for more than 0.3 s, with the hand or the packets gone for more than 2 s, or before the first packet, it publishes `NEUTRAL`. A gesture is never replayed after a gap. |
| **REQ-SAF-020** | `intent_node` shall change the intent only for a known gesture seen in 5 consecutive packets, no gesture shall map to arming, disarming or the override switch ([[Safety Rules]] #5), and the hand left over when one hand of a two-hand gesture drops shall never map to a command. |
| **REQ-SW-002** | `/gesture/intent` shall be published at 20 Hz as a JSON string with the keys `intent`, `reason`, `gesture`, `t`, `xy`, whatever the input. |

---

## ❓ 10. Open points

- [ ] **Default input:** make `topic` the default, or remove the UDP input.
- [ ] **Keep-alive rate:** confirm 10 Hz with the team.
- [ ] **Typed messages** instead of JSON strings ([[00 Node Overview|Node Overview]] §6).

---

## Glossary

| Term | Meaning |
| --- | --- |
| **Intent** | The action the operator asks for (for example `MOVE_LEFT`), published on `/gesture/intent`. |
| **JSON** | A text format for structured data, used inside the messages. |
| **Keep-alive** | A periodic message that proves the sender is still running. |
| **Node** | A single ROS 2 process that does one job and talks to others through topics. |
| **REQ ID** | A requirement identifier, `REQ-<area>-NNN`, registered in [[Requirements]]. |
| **Topic** | A named channel on which ROS 2 nodes publish and subscribe to messages. |
| **UDP** | User Datagram Protocol: used by the legacy input (`input_source:=udp`). |
