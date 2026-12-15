---
title: Mission_Node (intent → velocity target)
type: architecture
status: draft
date: 2026-10-16
project: SEA autonomous drone
tags:
  - ros2
  - mission
  - safety
aliases:
  - Mission Node
  - Mission Nodes
  - mission_node
---

# 🎯 Mission_Node: intent → velocity target

`mission_node` decides what the drone should do. It reads what the operator wants from `/gesture/intent` ([[03 Intent Node]]) and what the drone is doing from `/flight/state` ([[06 Flight Interface Node]]), and publishes a safe velocity target on `/mission/velocity_target`: only after a deliberate engage, limited, ramped, and only on the axes the pilot handed over.

> [!WARNING] Status: DRAFT
> The numbers (speeds, ramps, timeouts) are proposals still to be reviewed (§10, §12). Not flown yet on a real drone; in the simulator it flies through `controller_node` ([[05 Controller Node]]).

---

## 📍 1. Where it sits, and why it exists

```mermaid
flowchart LR
  I[intent_node] -->|"/gesture/intent<br/>20 Hz"| M["<b>mission_node</b>"]
  F["flight_interface (real, sim)<br/>or fake_flight_state (demo)"] -->|"/flight/state"| M
  M -->|"/mission/velocity_target<br/>TwistStamped, 20 Hz"| C["controller_node"]
  M -->|"/mission/state<br/>JSON"| LOG["live table, logs"]
```

`intent_node` answers "what does the **operator** want?". `mission_node` answers "what should the **drone** do, given what it is doing now?". All drone-specific rules and limits live here, in one place that is easy to review and test.

---

## 📦 2. The package

`drone/ground/src/mission/mission_node/`, image `rosrangers/mission:jazzy`:

| Piece | What it does |
| :--- | :--- |
| `mission_logic.py` | every rule of §5, no ROS imports |
| `mission_node.py` | the ROS wrapper: subscriptions, the 20 Hz timer, publishers, parameters |
| `fake_flight_state`, `fake_intent` | pretend inputs for testing without a drone or a camera (§7) |
| `launch/mission_demo.launch.py` | the node with its pretend inputs, to test it alone (§8.2) |

---

## 📥 3. Input

### 3.1 `/gesture/intent`

JSON from `intent_node` ([[03 Intent Node|03]] §4). Bad JSON or an unknown intent counts as `NEUTRAL`.

### 3.2 `/flight/state`

JSON from `flight_interface` (or `fake_flight_state` in the demo):

```json
{"link_ok":true,"esp_state":"STREAMING","override_active":true,"mask":11,"airborne":true}
```

The ground may command only while `link_ok` is true, `esp_state` is `STREAMING`, the pilot's override is on, and `mask` is 8, 11 or 15. Anything else, a missing field, or a message older than 0.5 s → `IDLE`. `airborne` is only shown in `/mission/state`.

### 3.3 Parameters

Declared in `mission_node.py` (`NUMBER_PARAMS`), read once at start-up. A value that is not a number stops the node; a value above a hard ceiling is clamped with a warning. The ones that matter for safety:

| Parameter | Default | Ceiling |
|---|---|---|
| `max_lateral_mps` | `0.3` | 0.5 |
| `max_vertical_mps` | `0.2` | 0.5 |
| `max_yaw_rate_dps` | `20.0` | 45 |
| `intent_timeout_sec` | `0.25` | |
| `flight_state_timeout_sec` | `0.5` | |
| `lock_hold_sec` | `1.0` | |

Agree changes with the team.

---

## ⚙️ 4. Processing

One 20 Hz timer, on every tick: check the intent is fresh (none for 0.25 s → `NEUTRAL`) → check the flight state → update the mode (§5.1) → intent to velocity (§5.2) → zero the axes the ground doesn't own (§5.3) → ramp and clamp (§5.5) → publish both outputs, always, even when zero.

---

## 🛡️ 5. Rules

### 5.1 Modes

```mermaid
stateDiagram-v2
  [*] --> IDLE
  IDLE --> WAITING: flight state OK
  WAITING --> ENGAGED: ENGAGE starts (both open hands)
  ENGAGED --> LOCKED: both fists held 1 s
  LOCKED --> ENGAGED: both fists held 1 s again
  WAITING --> IDLE: flight state not OK
  ENGAGED --> IDLE: flight state not OK
  LOCKED --> IDLE: flight state not OK
```

| Mode | Output | Meaning |
|---|---|---|
| `IDLE` | zero | not allowed to command (flight state not OK) |
| `WAITING` | zero (hold position) | override on, operator hasn't engaged |
| `ENGAGED` | from the intent | gestures move the drone |
| `LOCKED` | zero (hold position) | every gesture except the unlock is ignored |

- **Engage only on a new `ENGAGE`:** both open hands must *start* while `WAITING`, so hands already up never count.
- **Hands down while `ENGAGED`:** zero at once, still `ENGAGED`.
- **Flight state not OK:** `IDLE` from any mode; afterwards a new `ENGAGE` is needed. The pilot always wins.

### 5.2 Intent → velocity target

Body frame (REP-103): x forward, y **left**, z up, yaw positive = left. The table is `INTENT_DIRECTION` in `mission_logic.py`.

| Intent | Velocity |
|---|---|
| `MOVE_FORWARD` / `MOVE_BACKWARD` | x ±0.3 m/s |
| `MOVE_LEFT` / `MOVE_RIGHT` | y ±0.3 m/s |
| `CLIMB_UP` / `DESCEND_ONLY` | z ±0.2 m/s |
| `YAW_LEFT` / `YAW_RIGHT` | ±20 °/s |
| `ENGAGE`, `LOCK_TOGGLE`, `NEUTRAL`, unknown | 0 |

Zero means "hold position", not "let go of the sticks".

### 5.3 Axis masking

Only the axes in the override mask are commanded ([[ADR-010 MSP Override|ADR-010]]); the rest are zeroed:

| Mask | Ground owns |
|---|---|
| 8 | yaw |
| 11 | roll, pitch, yaw (throttle stays with the pilot) |
| 15 | all four |

### 5.4 Operator or recogniser gone: zero velocity

The node **never asks for a landing**. Hands down, a dead recogniser or a lost `/gesture/intent` all give zero velocity, mode unchanged. Landing is the descend gesture (mask 15) or the pilot.

### 5.5 Ramp and clamp

Speeding up is ramped (0 → 0.3 m/s in 0.6 s). Slowing down and stopping are immediate, so zero arrives within 0.25 s of losing the input. No value ever passes the limits or the ceilings.

### 5.6 Never

It never arms, disarms or touches the override switch, never keeps moving on stale or bad input, and sends one last zero target when it stops.

---

## 📤 6. Output

- `/mission/velocity_target`: `geometry_msgs/TwistStamped`, 20 Hz, always (zeros when not engaged), `frame_id` `base_link`.
- `/mission/state`: JSON for people and logs, on every change and at 2 Hz:

  ```json
  {"mode":"ENGAGED","mode_reason":"engage","intent":"CLIMB_UP","reason":"ok","gesture":"L:NONE+R:INDEX_UP","mask":11,"airborne":true,"land_request":false,"limited":["axis_not_owned:z"],"intent_age_ms":42}
  ```

  `mode_reason` says why the mode changed (for example `override_off`, `flight_state_stale`, `engage`, `lock`). `reason` is the intent's (`ok`, `intent_stale`, `intent_topic_lost`, ...). `limited` says why an axis is held back: `axis_not_owned:<axis>` or `ramping:<axis>`. All values are in `mission_logic.py`.
- Logs in `logs/mission/latest.log`: mode and intent changes, bad input, a health report every 5 s.

---

## 🎭 7. Pretend inputs

- **`fake_flight_state`** (demo mode only): publishes `/flight/state` at 10 Hz. Every field is a parameter you can change live (`ros2 param set /fake_flight_state <field> <value>`); `publish false` simulates a dead `flight_interface`. Never with a real drone.
- **`fake_intent`**: publishes `/gesture/intent`, either a scripted 29 s demo (`mode:=demo`, the script is `DEMO_SCRIPT` in `fake_inputs.py`) or one intent you change live (`mode:=constant`). Never next to `intent_node`.

---

## ▶️ 8. Run (Docker)

### 8.1 With the webcam

`make` starts `mission` with the chain and `fake_flight_state`. The pretend drone ships with `mask: 11` and `airborne: true` (`ground_bringup`'s `config/demo.yaml`); set `mask: 15` to give the ground throttle, then `docker compose restart fake_flight_state`.

### 8.2 On its own

```bash
docker compose run --rm mission ros2 launch mission_node mission_demo.launch.py   # mask:=, airborne:=, loop:= also work
```

### 8.3 In the simulator

`make sim` runs it against PX4 SITL, where `controller_node` flies its target. `make sim-smoke`, `make sim-hold` and `make sim-record` check it ([[PX4 SITL Setup]] §7).

---

## 🧪 9. Test

Automated: `make test`, `make smoke` and CI ([[01 ROS2 Nodes Installation|01]] §6). Test files: `test_mission_logic.py` (every rule, no ROS), `test_mission_node_ros.py`, `test_mission_node_process.py`, `test_launch_files.py`.

| Manual check | Expected |
| :--- | :--- |
| the demo (§8.2) | modes and velocities follow `DEMO_SCRIPT` |
| `ros2 param set /fake_flight_state override_active false` | `IDLE` and zero at once |
| `docker compose stop fake_flight_state` | `IDLE` within 0.5 s |
| stays `WAITING` with both open hands | lower both arms, then show them again (§5.1) |
| `CLIMB_UP` does nothing | expected with mask 11 |

---

## 🧭 10. Design decisions (for review)

| Decision | Why |
| :--- | :--- |
| **No land request**: operator or recogniser gone → zero velocity (hold position). **`safety-critical`, needs a team review** | Hands down is the normal "nothing"; landing stays with the descend gesture or the pilot |
| Engage only on a new `ENGAGE` | A gesture already shown, or a delivery gap, never starts motion |
| Lock needs both fists held 1 s; no timeout | Hard to do by accident; a locked drone never moves by itself |
| Hands down keeps `ENGAGED` | Lowering the arms is the normal "hold position" |
| A new `ENGAGE` after `IDLE` | A pilot hand-back never resumes motion by itself |
| Only speeding up is ramped | Zero within 0.25 s of losing input (REQ-SAF-017) |
| Stale or invalid `/flight/state` → `IDLE` | A dead `flight_interface` must not leave "override on" in place |
| Hard ceilings in code; bad parameters stop the node | No setting can pass the limits or start with a guessed value |

---

## 🔖 11. Requirement IDs

Registered in [[Requirements]] (status `draft`).

| ID | Requirement | Checked in |
|---|---|---|
| REQ-SAF-017 | Zero velocity within 0.25 s of losing `/gesture/intent`. | `test_mission_logic.py`, `test_mission_node_ros.py` |
| REQ-SAF-018 | Never command an axis outside the override mask. | `test_mission_logic.py`, `test_mission_node_ros.py` |
| not registered | Motion only starts after a deliberate `ENGAGE`. | `test_mission_logic.py`, `test_mission_node_ros.py` |
| REQ-CTL-001 | Speeds limited to 0.3 m/s lateral, 0.2 m/s vertical, 20 °/s yaw; ceilings 0.5 m/s and 45 °/s. | `test_mission_logic.py`, `test_mission_node_ros.py` |
| REQ-SW-001 | `/mission/velocity_target` at 20 Hz in every mode. | `test_mission_node_ros.py` |

---

## ❓ 12. Open points

- [ ] **Review §10** and agree the numbers; team review of the no-land-request decision (`safety-critical`).
- [ ] **Register the engage rule** as a REQ-SAF in [[Requirements]].
- [ ] **Land request** from the flight controller: what sets `land_request`.
- [ ] **Left/right convention** in the cage: operator frame vs drone frame.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Body frame** | Axes fixed to the drone: x forward, y left, z up (REP-103). |
| **Ceiling** | A hard-coded maximum that no parameter can exceed. |
| **Engage** | Going from `WAITING` to `ENGAGED` with both open hands: from then on gestures move the drone. |
| **Intent** | The action the operator asks for (for example `MOVE_LEFT`), published on `/gesture/intent`. |
| **Lock** | `LOCKED` mode: zero velocity, gestures ignored gestures until both fists are held again. |
| **Mask** | Which stick axes the pilot hands to the ground (8, 11 or 15). |
| **Pretend input** | A node that publishes made-up values so a node can be tested alone. |
| **Ramp** | Limiting how fast a target can increase, so motion starts smoothly. |
| **TwistStamped** | Standard ROS 2 message holding a linear and angular velocity with a timestamp and frame. |
