---
title: Flight Interface Node (attitude setpoint → drone, drone state → /flight/state)
type: architecture
status: draft
date: 2026-11-16
project: SEA autonomous drone
tags:
  - ros2
  - flight-interface
  - safety
aliases:
  - Flight Interface Node
  - flight_interface
---

# 📡 Flight_Interface: the ground ↔ drone link

`flight_interface` is the one node that talks to the drone. It sends the controller's setpoints to the drone and publishes the drone's real state on `/flight/state`, which `mission_node` and `controller_node` read. Every rule about when the ground may command the drone (link, E-stop, ARM, failsafe) lives here, under the ESP's own failsafe and the safety pilot.

> [!WARNING] Status: DRAFT
> Backends: `loopback` (no drone), `esp` (the drone's gateway firmware) and `px4` (simulation only). On the real drone the controller stays inactive ([[05 Controller Node|05]] §8) and the `esp` backend sends every setpoint as neutral for now, so nothing that reaches the drone has changed. Its rules are accepted decisions: [[ADR-025 flight_interface Ground Node|ADR-025]].

---

## 📍 1. Where it sits

```mermaid
flowchart LR
  C[controller_node] -->|"/control/attitude_setpoint"| FI["<b>flight_interface</b><br/>lifecycle node"]
  FI -->|"/flight/state<br/>10 Hz"| M[mission_node]
  FI <-->|"SETPOINT 50 Hz / STATE<br/>UDP + TCP"| ESP([ESP gateway])
  ESP -->|"MSP over UART"| FC([Betaflight FC])
  FI -->|"/fc/attitude, /fc/battery"| OUT([live table, logs])
```

In the simulation the `px4` backend replaces the ESP and the FC: it talks to PX4 SITL and also publishes the measured velocity the controller needs.

---

## 📦 2. The package

`drone/ground/src/flight_interface/flight_interface/`, image `rosrangers/flight_interface:jazzy`. The simulation runs the same node as the service `flight_interface_sim`, from the `sim` stage of the same Dockerfile (it adds `px4_msgs`, so the real image never carries PX4 code), with `config/sim.yaml` (backend `px4`).

| Piece | What it does |
| :--- | :--- |
| `guard.py` | every rule of §5, no ROS imports |
| `link_node.py` | the lifecycle node: timers, topics, services; all parameters at the top |
| `backends.py`, `esp_backend.py` | `loopback` and `esp` |
| `px4_backend.py`, `px4_logic.py` | `px4`, simulation only |
| `telemetry.py`, `fc_telemetry.py`, `msp.py` | FC values → `/fc/*` topics; the bench node (§8); the MSP client |

---

## 📥 3. Input

- `/control/attitude_setpoint` from `controller_node` ([[05 Controller Node|05]] §6). A setpoint older than 0.25 s gives neutral; the switch is logged once each way (`setpoint stale ...`, then `setpoint fresh again`). A malformed one is dropped with a warning.
- From the drone: `STATE`, `FC_HEALTH`, events and acks ([[Protocol Spec v0]]).
- The PSK, from a file only (never a ROS parameter, never in the image; in Docker only `psk.json` is mounted).
- Parameters: `backend`, `mask` (default 8), `hover_throttle`, the ESP address, rates and timeouts. A bad value fails `configure`. `mask` and `hover_throttle` must equal the controller's.

---

## ⚙️ 4. Processing

The node starts **unconfigured**: nothing goes to the drone until the operator runs `configure`, then `activate`. While active, a 50 Hz timer checks the link and the drone state, decides the setpoint through the guard and hands it to the backend. `deactivate` sends one last zero.

---

## 🛡️ 5. Rules

| Rule | In short |
| :--- | :--- |
| Watchdog | no valid drone state for 0.5 s → zero setpoints and `link_ok` false, so `mission_node` goes `IDLE` |
| Gate | a commanding setpoint needs `STREAMING`, override on, a known mask and the FC link alive; otherwise neutral |
| Limits | roll / pitch ≤ 15°, yaw rate ≤ 45 °/s, throttle within hover ± 0.15 (mask 15 only); beyond them, clamped. Axes outside the mask: level and hover throttle |
| Neutral | `active` false: the `esp` backend hands the sticks back to the pilot, and nothing on the ground holds position: the drone drifts unless the pilot holds it. The `px4` backend holds the point where neutral started, so a neutral moment looks calmer in the simulation than on the drone |
| ARM, RESUME | only on the operator's service call, never by itself, also not after a reconnect (REQ-SAF-023) |
| E-stop | `~/estop`: one neutral setpoint, then `BYE`; an unexpected error: `BYE` at once, no neutral (ADR-025 A7). Then nothing until `~/reset_estop` |
| No restart | a dead node stays dead; the ESP's failsafe takes over |
| ROS stays on this PC | the real mode's own domain and `LOCALHOST` discovery, so another laptop on the drone's Wi-Fi can't call its services |

Every rule with its reason: [[ADR-025 flight_interface Ground Node|ADR-025]].

---

## 📤 6. Output

- `/flight/state`: JSON, 10 Hz: link, ESP state, override, mask, `armed`, `estop`, `fc_link_ok` and more ([[Architecture Document]] §2).
- `/fc/attitude`, `/fc/battery` from the FC values, while fresh.
- Services: `~/estop`, `~/reset_estop`, `~/arm_control`, `~/resume`.
- With the `px4` backend: `/estimate/velocity` for the controller.
- Logs in `logs/flight_interface/latest.log` (`logs/flight_interface_sim/` in the simulation).

---

## ▶️ 7. Run (Docker)

The `flight_interface` service belongs to the **real** mode only, with `env/real.env` and `config/real.yaml` (backend `esp`). While it runs, `make`, `make sim`, the sim tests, `make down` and `make clean` refuse to start, so `/flight/state` never has two publishers.

- **`make real-dry`**: the real mode on the loopback backend: no drone, no PSK, nothing leaves the PC. Use it to rehearse the operator steps at a desk.
- **`make real`**: follow [[Safety Rules]] (props off on the bench, the safety pilot holds the radio). It checks `env/real.env`, the PSK file and that the ESP answers, starts the chain with `flight_interface` **unconfigured**, and prints the operator steps (configure, activate, ARM, E-stop; again with `make real-steps`). It never configures, activates or ARMs by itself.
- **`make real-down`** asks first: it cuts the drone's link on purpose, and the ESP's failsafe takes over.
- **Simulation**: `make sim` and the sim tests (`sim-smoke`, `sim-hold`, `sim-sequence`, `sim-record`) run `flight_interface_sim`, configured and activated by the start script ([[PX4 SITL Setup]] §7).

Create the PSK file once with `make psk-file`, and again after the PSK changes.

---

## 🧪 8. Test, and the bench node

`make smoke` runs the package tests inside the image and checks that the loopback node's `/flight/state` reaches `mission_node`; CI runs them in `ground-ros2`. Test doubles: `test/fake_esp.py` and `test/fake_fc.py`.

`fc_telemetry` is a second, read-only node in the package: it polls the FC over MSP (USB or the ESP's bridge) and publishes the same `/fc/*` topics, for bench work. It has no compose service. `msp.py` is also used by the bench tools in `drone/tools/bench/`.

---

## 🔖 9. Requirement IDs

| ID | Requirement | Checked in |
|---|---|---|
| REQ-SAF-023 | The ground never sends ARM on its own. | `test_guard*.py`, `test_link_node*.py` |
| REQ-SAF-017 | Neutral within 0.25 s of losing the setpoint. | `test_guard.py`, `test_link_node_ros.py` |
| REQ-NAV-001 | Position hold in SITL (with the controller and the `px4` backend). | `make sim-hold` ([[PX4 SITL Setup]] §7.5) |

---

## ❓ 10. Open points

- [ ] **E-stop time** measured end to end on the bench (ADR-025 C3).
- [ ] **A compose service for `fc_telemetry`**, if the bench needs it outside a native workspace.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **ARM** | Here `ARM_CONTROL_REQUEST`: asks the ESP to start passing the ground's setpoints to the FC. Not the motor arm, which stays with the pilot. |
| **Backend** | The part of the node that talks to one kind of drone: `loopback`, `esp`, `px4` (simulation only). |
| **E-stop** | Emergency stop: neutral, then `BYE`, then nothing until reset. |
| **ESP** | The ESP8266 Wi-Fi module on the drone: the bridge between the ground PC and the FC. |
| **FC** | Flight controller: the Betaflight board that stabilises the drone. |
| **Guard** | The rules in `guard.py` that decide whether a setpoint may go to the drone. |
| **Lifecycle node** | A ROS 2 node with managed states (unconfigured, inactive, active), changed with `ros2 lifecycle set`. |
| **Loopback** | A backend with no drone, so the node can be tried alone. |
| **MSP** | MultiWii Serial Protocol: how the ESP talks to the Betaflight FC. |
| **Neutral** | `active` false: no command; the pilot's sticks (or PX4's hold in the simulation). |
| **PSK** | Pre-shared key: the secret the ground and the ESP use to authenticate the session. |
| **REQ ID** | A requirement identifier, `REQ-<area>-NNN`, registered in [[Requirements]]. |
| **Watchdog** | A timer that zeroes the output when the drone state stops arriving. |
