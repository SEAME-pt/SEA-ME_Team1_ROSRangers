---
title: ADR-011 — FC UART Allocation
type: adr
status: accepted
date: 2026-10-12
updated: 2026-12-03
project: SEA autonomous drone
aliases:
  - D11
  - D11 FC UART Allocation
tags:
  - adr
  - hardware
  - uart
---

# ADR-011 — FC UART Allocation

> [!success] Status: ACCEPTED (team, 2026-10-12). Continuity checks done 2026-10-16 (see the update below).
> Accepts **P3**, resolves **FC-02** and partly resolves **FC-01** in [[ESP_to_FC]].

> [!info] Update 2026-10-16: physical checks done (GitHub #16)
> - ELRS wires confirmed on **R2/T2** with a multimeter. UART2 certainty is now High.
> - **T4/R4**: continuity to the MCU side, no shorts to neighbouring pads. The continuity condition in §3 is met.
> - The UART decision does not change.
> - The ELRS red wire is on **5V**, not on DV5V (the receiver pad in the vendor wiring diagram). The team will move it to **DV5V** to free the 5V pad and to keep radio interference low. This changes the ELRS wiring, so it is an exception to "no change to the existing ELRS wiring" below and is reviewed on its own under REQ-SAF-008 (was SAF-08) (GitHub #41). UART2, R2/T2 and the receiver configuration stay the same.

> [!info] Update 2026-10-20: ELRS and ESP state (GitHub #55)
> - The ESP is soldered to **UART4** (T4/R4) since 2026-10-19, with wires that are easy to remove ([[ADR-021 Removable ESP Connector|ADR-021]]).
> - **Update 2026-10-26:** the ESP was re-soldered directly, wires end to end, no connector ([[ADR-021 Removable ESP Connector|ADR-021]] update, #69).
> - The ELRS antenna is soldered, and the ELRS 5 V wire is on **DV5V** (GitHub #41).
> - **The failsafe has not been tested yet.** The ELRS failsafe re-test under the SAF-08 review is still open (GitHub #22 and #41 stay open).
> - **Update 2026-11-05:** the ELRS failsafe was re-tested on 2026-10-22 and 2026-10-28. GitHub #22 and #41 are closed.
> - The UART decision does not change.

## 1. Context (team inspection + Betaflight CLI)

| UART | Betaflight function today | Pads | Source / certainty |
|---|---|---|---|
| UART1 | none | **T1, R1 free** | [[2.5 Drone]] #24, High |
| UART2 | Serial RX (CRSF) | R2/T2 under the ELRS wires (5V, G, R2, T2) | [[2.5 Drone]] #22, Medium → **High** (multimeter, 2026-10-16) |
| UART3 | IRC Tramp VTX | T3/R3 near the VTX pads | CLI, [[ESP_to_FC]] §2 |
| UART4 | none | **T4, R4 exposed** | team pad list, 2026-10-12. Continuity OK, no shorts (2026-10-16) |
| UART6 | none | only on the digital-VTX connector (R6/T6) | [[2.5 Drone]] |

The board target `ODDITYRCF7AIO` defines UART4 as PA0 (TX) / PA1 (RX). There is no UART5.

## 2. Decision

| Device | UART | Serial ID (CLI) |
|---|---|---|
| ELRS receiver | **UART2**, unchanged | 1 |
| Tramp VTX | **UART3**, unchanged | 2 |
| **ESP (MSP)** | **UART4 (T4/R4)** | 3 |
| Spare / fallback for the ESP | UART1 (T1/R1) | 0 |

### Update 2026-11-24: UART1 goes to the MTF-02P (team decision)

| Device | UART | Serial ID (CLI) |
|---|---|---|
| **MicoAir MTF-02P** (flow + ToF height, MSP, 115200) | **UART1 (T1/R1)** | 0 |

- UART1 was the only free UART ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-24). **The ESP now has no spare FC UART**: if UART4 fails, the fallback has to be found again (UART6 is only on the digital-VTX connector).
- Wiring is crossed like the ESP's (sensor TX → R1, sensor RX → T1, 5V, GND; [[Wiring and Pinout]]). Not soldered yet: the drone has not arrived.
- Before soldering: continuity-check T1/R1 to the MCU side and check for shorts, as for T4/R4 (§3). After: set the port in Betaflight, save a new `diff all`, check height and flow in the Sensors tab, and measure the sensor's current on the FC 5V rail it shares with the ESP, props off ([[Safety Rules]] #1).

### Update 2026-12-03: UART1 checked with the MTF-02P (#108)

- The MTF-02P is soldered to UART1 (sensor TX → R1, sensor RX → T1) and Betaflight reads it at 115200 (`serial UART1 1 115200 57600 0 115200`, MSP). It also needs `feature RANGEFINDER` and `feature OPTICALFLOW` ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-12-03).
- On the sensor, both protocol jumpers (PX4 and ArduPilot, silkscreen "INAV") must be bridged, otherwise nothing Betaflight reads arrives on UART1. Betaflight 2026.12 adds Micolink for this sensor, so the jumpers and this port setting may change after a firmware update ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-12-03).
- 5V rail: a steady 5.07 V at the sensor's V and G pins, on battery only, with the ESP on the same rail, both idle and with a phone joined to the ESP's access point. This is voltage, not current; a multimeter does not catch short peaks.

## 3. Consequences

- No change to the existing ELRS or VTX wiring (REQ-SAF-008). Exception: the ELRS power wire moves from 5V to DV5V (2026-10-16 update, GitHub #41).
- Before soldering: continuity-check T4/R4 to the MCU side and check for shorts to neighbouring pads ([[ESP_to_FC]] §10.1). **Done 2026-10-16, passed** (GitHub #16).
- The ThoneFlow does not go on an FC UART: Betaflight 4.5.1 has no optical-flow driver ([[ADR-016 Flow Sensor Path|ADR-016]]). *2026-11-24: the ThoneFlow is dropped; the MTF-02P goes on UART1 (update above).*

## 4. Related pages

- [[Wiring and Pinout]] · [[Betaflight Setup]] · [[Decision Register]]

> 2026-10-20: requirement IDs renumbered to the `REQ-<cat>-NNN` scheme (see [[Requirements]], issue #57). Old IDs are kept in brackets. The decision is unchanged.

## 5. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **CRSF** | Crossfire serial protocol: the serial wire format between the ELRS receiver and the FC (UART2), and between the radio and its ELRS module. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **VTX** | Video transmitter: hardware that sends the aircraft video feed. |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **CLI** | Command-line interface: here the Betaflight CLI in the Configurator, used for `diff all` and `status`. |
| **MCU** | Microcontroller unit: the processor chip (STM32F722 on the FC, ESP8266 on the ESP module). |
| **REQ-SAF-001 to 008** | Safety requirements (old IDs SAF-01 to SAF-08) defined in ESP_to_FC §8 and registered in [[Requirements]]: independent ELRS path, pilot takeover, no arming from code. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
