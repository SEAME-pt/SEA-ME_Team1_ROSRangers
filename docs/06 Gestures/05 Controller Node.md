---
title: Controller_Node (velocity target → attitude setpoint)
type: architecture
status: draft
date: 2026-11-24
project: SEA autonomous drone
tags:
  - ros2
  - controller
  - safety
aliases:
  - Controller Node
  - controller_node
  - cascade controller
---

# 🎛️ Controller_Node: velocity target → attitude setpoint

`controller_node` sits between [[04 Mission Node|mission_node]] and [[06 Flight Interface Node|flight_interface]]. It turns the velocity `mission_node` wants ("0.3 m/s to the right") into the attitude that gets the drone there (roll, pitch, yaw rate, throttle), using the velocity the drone really has. It is the outer loop of a cascade: the inner loop, attitude → motors, stays in the flight controller.

> [!WARNING] Status: DRAFT
> It flies only where a measured velocity exists: in the simulation (PX4 SITL), where `make sim-hold` holds 60 s within REQ-NAV-001. On the real drone nothing publishes a measured velocity, so it stays inactive (§8). Its rules are accepted decisions: [[ADR-025 flight_interface Ground Node|ADR-025]] C1 and §2.4.

---

## 📍 1. Where it sits, and why it exists

```mermaid
flowchart LR
  M[mission_node] -->|"/mission/velocity_target<br/>20 Hz"| C["<b>controller_node</b>"]
  E["flight_interface (px4, sim only)"] -->|"/estimate/velocity"| C
  C -->|"/control/attitude_setpoint<br/>JSON, 50 Hz"| FI[flight_interface]
  FI -.->|"/flight/state"| C
```

The mission thinks in velocities; the flight controller holds an attitude. Something on the ground closes the loop between them, and it is the same code in the simulation and on the drone, so what passes in SITL is what would fly. Only the source of the measured velocity changes.

---

## 📦 2. The package

`drone/ground/src/controller/controller_node/`, image `rosrangers/controller:jazzy`:

| Piece | What it does |
| :--- | :--- |
| `controller_logic.py` | the control law and every rule of §5, no ROS imports; worked examples in its comments |
| `controller_node.py` | the node: three subscriptions, one 50 Hz timer, parameters |
| `spin.py` | clean stop: one last inactive setpoint, exit 0; a bad parameter → exit 1 |

---

## 📥 3. Input

- `/mission/velocity_target` (`TwistStamped`, body frame) from `mission_node`.
- `/estimate/velocity` (`TwistStamped`, body frame): the measured velocity. Only `flight_interface`'s `px4` backend publishes it, in the simulation.
- `/flight/state` from `flight_interface`: whether the output actually reaches the vehicle. It only decides whether the integrators run (§4).
- Parameters (`controller_node.py`):

| Parameter | Default | real / sim mode |
| :--- | :--- | :--- |
| `mask` | 8 | 8 / 15 |
| `hover_throttle` | 0.0 (not measured: always inactive) | not set / 0.73 |
| `rate_hz` | 50 | |
| gains `kp_xy`, `ki_xy`, `kp_z`, `ki_z` | 1.0, 0.2, 0.3, 0.05 | |
| `tilt_cap_deg`, `throttle_band` | 15, 0.15 | |

`mask` and `hover_throttle` must equal `flight_interface`'s: where a mode file sets them, it sets them in both sections (`real.yaml` sets no `hover_throttle`: not measured on the drone), and `test_config.py` checks they agree. The gains, limits and timeouts can be retuned live with `ros2 param set` (a bad value is refused). `hover_throttle` can change live only to 0.0 (a pause: always inactive) and back to its start value. `mask`, `rate_hz` and the topics need a restart.

---

## ⚙️ 4. Processing

One PI loop per axis on the velocity error (target − measured), 50 times a second:

| Axis | Error → output |
| :--- | :--- |
| Forward / left | wanted acceleration → tilt: pitch for forward, roll for left |
| Up | throttle around the hover throttle, corrected for tilt |
| Yaw | the target yaw rate, passed through |

The integrators run only while the output reaches the vehicle, so nothing builds up while the pilot flies. They stop growing at the output limits (anti-windup). Axes outside the mask get level attitude and the hover throttle.

---

## 🛡️ 5. Rules

| Rule | In short |
| :--- | :--- |
| Input clamp | the target is clamped first: 0.5 m/s horizontal, 0.5 m/s vertical, 45 °/s yaw |
| Stale target | older than 0.25 s → a zero target: hold zero velocity (REQ-SAF-017) |
| Active | only with a measured velocity from the last 0.25 s and a measured hover throttle |
| Limits | roll and pitch ≤ 15° each, throttle within hover ± 0.15; `flight_interface` checks them again |
| Inactive | `active` false with a `reason`: `flight_interface` sends neutral |

Every rule with its reason: [[ADR-025 flight_interface Ground Node|ADR-025]].

---

## 📤 6. Output

`/control/attitude_setpoint`: JSON on `std_msgs/String`, 50 Hz, active or not:

```json
{"roll": -3.0, "pitch": 1.5, "yaw_rate": 0.0, "throttle": 0.74, "active": true, "reason": "ok"}
```

Degrees, °/s and throttle 0–1, REP-103 signs. `reason` is `ok`, `no_velocity`, `stale_velocity`, `no_hover_throttle` or `stopped`. Logs in `logs/controller/latest.log`; the live table's CONTROL row shows it ([[01 ROS2 Nodes Installation|01]] §4.6).

---

## ▶️ 7. Run and test

The `controller` service runs in the real and sim modes (and the sim tests); the demo runs none.

| Mode | Measured velocity | What it does |
| :--- | :--- | :--- |
| real (`make real`) | none | inactive: `flight_interface` sends neutral |
| sim (`make sim`, `sim-smoke`, `sim-hold`, `sim-record`) | from PX4 | flies ([[PX4 SITL Setup]] §7) |

Tests: `test_controller_logic.py` (signs, saturation, anti-windup, staleness, masks; no ROS), `test_controller_node_ros.py`, `test_controller_node_process.py`, and `test_ceilings_match.py`, which checks the ceilings and mask axes against `mission_node`'s (skipped in `make smoke`, whose image has no `mission_node`). End to end: `make sim-smoke`, `make sim-hold`.

---

## 🛩️ 8. On the real drone

The controller is not used on the drone. Betaflight's Position Hold holds position with the flow sensor ([[ADR-016 Flow Sensor Path|ADR-016]]), and gestures will move the drone by nudging it: a roll or pitch deflection beyond Betaflight's `pos_hold_deadband` becomes a target velocity, and on release the drone brakes and holds the new point. That needs a roll / pitch mask on the drone, and is flown only after the cage ([[ADR-025 flight_interface Ground Node|ADR-025]] F29). Using the controller on the drone would be a new ADR-016 decision.

---

## 🔖 9. Requirement IDs

| ID | Requirement | Checked in |
|---|---|---|
| REQ-NAV-001 | Position hold in SITL: 0.25 m horizontal, ±0.15 m vertical, 60 s. | `make sim-hold` |
| REQ-SAF-017 | Zero within 0.25 s of losing the target. | `test_controller_logic.py`, `make sim-smoke` |
| REQ-SAF-018 | No command on an axis outside the mask. | `test_controller_logic.py`, `make sim-smoke` |

---

## ❓ 10. Open points

- [ ] **Yaw-only pass-through on the drone** (mask 8) once the bench allows it (ADR-025 F6).
- [ ] **Real-drone gains**: the defaults are starting values, tuned in the cage if the controller is ever used there.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Anti-windup** | The integrator stops growing while the output is already at its limit. |
| **Attitude setpoint** | Roll, pitch, yaw rate and throttle that the drone should hold. |
| **Cascade controller** | Two loops in a row: the ground's velocity loop sets the attitude, the flight controller's attitude loop sets the motors. |
| **Gain** | A multiplier in the loop: how strongly it reacts. |
| **Hover throttle** | The throttle (0–1) that holds the drone level in the air; 0.0 means not measured. |
| **Measured velocity** | The velocity the drone really has, on `/estimate/velocity`: from PX4, in the simulation only. |
| **PI loop** | Proportional + integral control: reacts to the error now (P) and to the error built up over time (I). |
| **REP-103** | The ROS convention for units and axes: x forward, y left, z up. |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
