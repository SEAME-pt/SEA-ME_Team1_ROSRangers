---
title: Sim-to-Real Report (Module 1)
type: report
status: draft
date: 2026-11-30
project: SEA autonomous drone
aliases:
  - Sim-to-Real
tags:
  - deliverable
  - simulation
  - module-1
---

# Sim-to-Real Report (Module 1)

> [!info] Status: draft (2026-11-30). Run 2 (Betaflight SITL) is automated and passed its first run (§4); runs 1 and 3 and two open decisions are listed in §5. Due 2026-12-11 (#244, REQ-SYS-002).

Module 1 asks for "the same commanded motion in simulation and on hardware, with the measured difference". There are no props-on flights until the flight cage is set up (#239), so the hardware side is props off and measures the **command path**, where [[ADR-019 Sim Backends|ADR-019]] says the gap is largest: PX4 takes attitude setpoints, Betaflight takes stick values.

## 1. The command sequence

One fixed script for every run: `drone/tools/sim2real/sequence.py`.

| Part | Steps |
|---|---|
| Start | level 2 s |
| Each of roll, pitch, yaw rate | +300, level, −300, level, +1000, level, −1000, level: each move held 1 s, each level 0.5 s |
| End | level 2 s |

22 s in all, at 50 Hz (the `SETPOINT` rate). Values are SETPOINT mode 1 stick units (−1000…1000, [[Protocol Spec v0]] §3). Throttle is not commanded: mask 11 ([[ADR-010 MSP Override|ADR-010]] stage 2) leaves it with the pilot. The channel values the ESP sends for each step come from the same `setpoint_to_rc()` as the gateway's Python twin (ADR-007): +300 → 1650 µs, −1000 → 1000 µs.

## 2. The three runs

| Run | Where | What is logged | State |
|---|---|---|---|
| 1 | PX4 SITL, `flight_interface` `px4` backend (#199) | the setpoints PX4 receives and its attitude response | **To do.** Needs the degrees ↔ stick units mapping (§5) |
| 2 | Betaflight 2026.6.2 SITL | the channels sent (`MSP_SET_RAW_RC`, as the ESP) and the channels the FC reports (`MSP_RC`), with times | **Automated:** `drone/tests/sitl/test_sim2real_sequence.py`, in CI's `betaflight-sitl` job and `make test-sitl` |
| 3 | The drone, props off | `MSP_RC` over the FC's USB (`msp_check.py rc`), on the same laptop clock as the sender | **To do.** Needs #236 (mask) and a decision on F6 (§5) |

## 3. How it is measured

- **Command → FC latency:** for each step, the time from its first send to the first `MSP_RC` reading that shows its values (median, p99, max over all steps).
- **Send rate and loss:** setpoints sent per second, and sends with no reading.
- **Channel values:** the value the FC shows for each step, simulation against hardware.
- **Not on the ESP's own timing:** the drone run reads `MSP_RC` over USB, which slowed the UART4 replies in #123 (case B, median RTT 25 → 147 ms). The USB poll rate is reported with the numbers.

Logs: CSV, one row per setpoint (`t_send_s`, `step`, `cmd_*`, `t_read_s`, `rc_*`). `drone/tools/sim2real/analyze.py <log> [--plot out.png]` prints the numbers and draws sent against read back per axis. On the drone the sender and the reader are two programs on the same laptop: `msp_check.py --usb rc --log` logs each `MSP_RC` answer with `time.monotonic()`, and `drone/tools/sim2real/merge.py` joins it with the sender's log into the same run log. There, a send without a reading means the USB poll did not come between two sends, not a lost frame.

## 4. Results

### Run 2: Betaflight SITL

First run, 2026-11-30, local (`drone/tests/sitl/test_sim2real_sequence.py`, Betaflight 2026.6.2 SITL with `override.cli`, mask 11):

| | Result |
|---|---|
| Steps that reached the FC | 26 of 26, every channel value as sent |
| Command → FC latency | median 31.5 ms, p99 42.1 ms, max 42.1 ms |
| Setpoints sent / without a reading | 1,100 / 0 |
| Send rate | 47.4 Hz (target 50) |
| Throttle | the pilot's (1100 µs) throughout: never set over MSP (mask 11) |

The send rate is below 50 Hz because each tick sends `MSP_SET_RAW_RC` and reads `MSP_RC`, and SITL answers MSP once per pass of its SERIAL task, which runs at 100 Hz as on the drone: one send + readback takes about 21 ms (median). The same limit was measured on the drone (#252). The latency includes that readback, so it is an upper bound for the FC taking the value.

_[TBD: the CI run on `dev` and the plot (`analyze.py --plot`).]_

### Run 1: PX4 SITL

_[TBD]_

### Run 3: the drone, props off

_[TBD]_

### Position hold in SITL (REQ-NAV-001)

`make sim-hold` (#199): see [[PX4 SITL Setup]] §7.5 and [[07 Controller Node]].

## 5. Open decisions and limits

1. **Run 3 can't go through `flight_interface` today.** Its ESP backend sends every setpoint as mode 0, neutral ([[ADR-025 flight_interface Ground Node|ADR-025]] F6, kept by F29), so the FC would only see 1500. Options (asked on #244, 2026-11-30): (a) send the sequence with `ground_link.py` (mode 1) under the bench exception to REQ-SAF-023, which measures ESP → FC but not `flight_interface`; (b) a bench-only F6 exception decided by the safety pilot, with a dated ADR-025 entry.
2. **Degrees ↔ stick units.** `/control/attitude_setpoint` is in degrees, SETPOINT mode 1 in stick units, and no mapping is defined (F6). Proposed for ANGLE mode: full stick = `angle_limit` (15°), yaw rate against the rate profile's full-stick rate. Run 1 needs it.
3. **Not measured, and why:** how the drone flies (position hold in the cage, REQ-NAV-002) waits for the cage (#239, #240). If #240 runs before 2026-12-11, its numbers are added.

## 6. Related pages

[[Architecture Document]] · [[ADR-019 Sim Backends|ADR-019]] · [[ADR-010 MSP Override|ADR-010]] · [[ADR-025 flight_interface Ground Node|ADR-025]] · [[PX4 SITL Setup]] · [[Testing Strategy]] · [[Study Plan v2]]

## 7. Glossary

| Term | Meaning |
| --- | --- |
| **Sim-to-real** | Comparing the same commands in simulation and on the real hardware, to see how far the simulation can be trusted. |
| **SITL** | Software-in-the-loop: the flight stack (PX4 or Betaflight) running on a PC instead of the FC. |
| **Command path** | Ground → ESP → FC: how a setpoint becomes a stick value on the FC. |
| **Stick units** | SETPOINT mode 1 values, −1000…1000, mapped by the ESP to 1000–2000 µs RC channels. |
| **`MSP_RC`** | MSP request that returns the RC channel values the FC is using, MSP Override included. |
| **Mask** | `msp_override_channels_mask`: which channels MSP Override may set (11 = roll, pitch, yaw). |
| **F6** | The ADR-025 rule that the ESP backend sends only neutral (mode 0) until the controller can drive the drone. |
