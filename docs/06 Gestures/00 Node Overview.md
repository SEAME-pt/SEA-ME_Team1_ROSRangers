---
title: Node Overview
type: architecture
status: draft
date: 2026-10-16
project: SEA autonomous drone
tags:
  - ros2
  - ground
  - architecture
aliases:
  - Node Overview
---

# 🗺️ Node Overview: the ground software, node by node

The ground PC runs a small set of ROS 2 nodes, each with one job. Together they turn what the operator shows a webcam into a safe command for the drone, and bring the drone's state back. This page shows how the pieces fit; each node has its own short note.

> [!WARNING] Safety first
> No node ever arms, disarms or touches the override switch. The radio and the safety pilot always win over code ([[Safety Rules]]).

---

## 🔄 1. The nodes

```mermaid
flowchart LR
  W[Webcam] --> G[gesture_node]
  G -->|"/gesture/raw"| I[intent_node]
  I -->|"/gesture/intent"| M[mission_node]
  M -->|"/mission/velocity_target"| C[controller_node]
  C -->|"/control/attitude_setpoint"| FI[flight_interface]
  FI -->|"/flight/state"| M
  FI -->|"/estimate/velocity (sim)"| C
  FI <-->|"Wi-Fi: UDP / TCP"| E[ESP8266 on the drone]
  FI <-->|"sim only"| PX4[PX4 SITL]
  E -->|"MSP over UART"| FC[Betaflight FC]
```

| Node | What it adds to the whole | In → out | Status |
| :--- | :--- | :--- | :--- |
| `gesture_node` ([[02 Gesture Node\|02]]) | turns the camera picture into a gesture name | webcam → `/gesture/raw` | ==🟢built== |
| `intent_node` ([[03 Intent Node\|03]]) | decides what the **operator** wants and filters noise and lost hands | `/gesture/raw` → `/gesture/intent` | ==🟢built== |
| `mission_node` ([[04 Mission Node\|04]]) | decides what the **drone** should do: modes, limits, owned axes | `/gesture/intent` + `/flight/state` → `/mission/velocity_target` | ==🟢built== |
| `controller_node` ([[05 Controller Node\|05]]) | turns a velocity into an attitude, using the measured velocity | `/mission/velocity_target` + `/estimate/velocity` → `/control/attitude_setpoint` | ==🟢built==, flies in the simulator only |
| `flight_interface` ([[06 Flight Interface Node\|06]]) | the one node that talks to the drone, and the last safety gate | setpoints → ESP (or PX4), drone → `/flight/state` | ==🟢built== |
| `fake_flight_state`, `fake_intent` ([[04 Mission Node\|04]] §7) | test without a drone or a camera | made-up `/flight/state`, `/gesture/intent` | ==🟠pretend, never with a real drone== |
| `perception_node` | detection rules for Module 2 (§5) | logic and tests only, no node yet | ==🟠skeleton== |

How to run and test them all: [[01 ROS2 Nodes Installation|01]].

---

## 🛡️ 2. Safety rules every node follows

| Rule | Where |
| :--- | :--- |
| Silence is a fault: a node that stops hearing its input falls back to zero velocity or neutral, never "keep going" (see the warning below) | every node; timeouts in each note |
| Motion only after a deliberate `ENGAGE` | `mission_node` ([[04 Mission Node\|04]] §5.1) |
| Only the axes the pilot handed over (the override mask) are commanded | `mission_node`, `controller_node`, `flight_interface` |
| Hard speed and tilt limits, checked again in the last node | `mission_node`, `controller_node`, `flight_interface` |
| Nothing goes to the drone until the operator configures and activates `flight_interface` | `flight_interface` ([[06 Flight Interface Node\|06]] §4) |
| Never arm, disarm or change the override switch (REQ-SAF-003/004) | every node |

> [!WARNING] Zero is not always a hover
> Zero velocity is a "hold position" target, but on the real drone the controller stays inactive and `flight_interface` sends neutral: the sticks go back to the pilot, and nothing on the ground holds position. The drone drifts unless the pilot (or Betaflight's own Position Hold) holds it. In the simulation PX4 holds the point, so a neutral moment looks calmer there than it will on the drone ([[06 Flight Interface Node|06]] §5).

---

## 📁 3. Where the files live

| What | Where |
| :--- | :--- |
| One folder per node: its ROS 2 package, tests and Dockerfile | `drone/ground/src/<component>/` |
| Mode launch and parameter files (demo, real, sim) | `drone/ground/src/bringup/ground_bringup/` |
| Tests of the nodes together | `drone/tests/ros/` |
| `Makefile`, `docker-compose.yml` | `drone/ground/` |
| Logs (not in Git) | `drone/ground/logs/` |

---

## ▶️ 4. Run and test

`cd drone/ground && make` starts the demo; `make sim` flies the simulated drone; `make real` starts the real mode. Everything else, including the tests: [[01 ROS2 Nodes Installation|01]].

---

## 🚀 5. Module 2

No gestures in Module 2: the use cases are highway inspection and follow and record ([[ADR-026 Module 2 Use Case Highway Inspection|ADR-026]]). The nodes are changed as that needs. The trained gesture classifier and the car / arm adapter planned for Module 2 are dropped.

---

## ❓ 6. Open points

- [ ] **Typed messages** (`drone_msgs`): `/gesture/intent`, `/mission/state` and `/flight/state` are JSON strings today. A message package would make them typed; changing one is a contract change between tracks.
- [ ] **Operator display**: show the mode, intent and reason from `/mission/state` to the operator. Display only, never commands.

---

## Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **Attitude setpoint** | Roll, pitch, yaw rate and throttle: what the controller asks the drone to hold. |
| **ESP** | The ESP8266 Wi-Fi module on the drone: the bridge between the ground PC and the flight controller. |
| **FC** | Flight controller: the Betaflight board that stabilises the drone. |
| **Mask** | Which stick axes the pilot hands to the ground: 8 yaw, 11 adds roll and pitch, 15 all four. |
| **MSP** | MultiWii Serial Protocol: how the ESP talks to the Betaflight FC. |
| **Node** | One ROS 2 program with one job. |
| **Pretend input** | A node that publishes made-up values so another node can be tested alone. Never with a real drone. |
| **PX4 SITL** | The PX4 flight stack running on the PC against a simulator (Gazebo); used only in simulation. |
| **ROS 2** | The robotics framework the ground nodes are built on. |
| **Topic** | A named channel on which ROS 2 nodes publish and subscribe to messages. |
