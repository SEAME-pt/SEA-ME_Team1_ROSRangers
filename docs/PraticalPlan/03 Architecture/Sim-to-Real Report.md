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

> [!info] Status: draft (2026-11-30). Run 2 (Betaflight SITL) is automated and passed (§4). The degrees ↔ stick units mapping (§1.1) and run 3's path (§5) were decided on 2026-11-30. Runs 1 and 3 are still to do. Due 2026-12-11 (#244, REQ-SYS-002).

Module 1 asks for "the same commanded motion in simulation and on hardware, with the measured difference". There are no props-on flights until the flight cage is set up (#239), so the hardware side is props off and measures the **command path**, where [[ADR-019 Sim Backends|ADR-019]] says the gap is largest: PX4 takes attitude setpoints, Betaflight takes stick values.

## 1. The command sequence

One fixed script for every run: `drone/tools/sim2real/sequence.py`.

| Part | Steps |
|---|---|
| Start | level 2 s |
| Each of roll, pitch, yaw rate | +300, level, −300, level, +1000, level, −1000, level: each move held 1 s, each level 0.5 s |
| End | level 2 s |

22 s in all, at 50 Hz (the `SETPOINT` rate). Values are SETPOINT mode 1 stick units (−1000…1000, [[Protocol Spec v0]] §3). Throttle is not commanded: mask 11 ([[ADR-010 MSP Override|ADR-010]] stage 2) leaves it with the pilot. The channel values the ESP sends for each step come from the same `setpoint_to_rc()` as the gateway's Python twin (ADR-007): +300 → 1650 µs, −1000 → 1000 µs.

### 1.1 Stick units ↔ degrees on the drone

Agreed on #244 on 2026-11-30 (BrunoBMFT): full stick is `angle_limit` (15°) for roll and pitch, and the full-stick rate for yaw. Betaflight 2026.6.2 does **not** map the stick linearly, though. It passes the deflection `d` (−1…1, 500 µs from the centre) through its ACTUAL rate curve, and in ANGLE mode it scales the angle target with the same curve:

- `rate(d) = 70·d + 600·d·|d|` °/s (`fc/rc.c` `applyActualRates`, expo 0)
- `angle(d) = angle_limit × rate(d) / 670` (`flight/pid.c` `pidLevel`)

The drone's values: `angle_limit = 15` (the baseline `diff all`); the rates at the defaults, read in Betaflight SITL on 2026-11-30: ACTUAL, centre 70 °/s (`rc_rate` 7), max 670 °/s (`srate` 67), expo 0, deadband 0. The functions are in `drone/tools/sim2real/sequence.py` (`angle_deg`, `yaw_rate_dps` and their inverses), with unit tests.

| Stick units | µs | Roll / pitch target | Yaw rate |
|---|---|---|---|
| 2 (one µs) | 1501 | 0.003° | 0.14 °/s |
| 222 | 1611 | 1.0° | **45 °/s: the guard's yaw cap** |
| 300 | 1650 | **1.7°** (not 4.5°) | 75 °/s |
| 555 | 1777 | **5.0°** | 223 °/s |
| 1000 | 2000 | 15° | 670 °/s |

- **Resolution:** the ESP maps 2 stick units to 1 µs (`v / 2`). Near the centre one µs is 0.14 °/s of yaw and 0.003° of angle; at the 45 °/s cap it is about 0.68 °/s of yaw.
- **The guard's yaw cap** (45 °/s, `guard.py`) is about ±222 units, not ±67 as a linear mapping would give.
- **Not checked by motion in Betaflight SITL:** its accelerometer is off (`override.cli`) and no physics simulator is attached, so SITL reaches no attitude or rate to compare. The mapping is checked against Betaflight's source and against the settings read from SITL; the motion is compared in run 1 (PX4 SITL). Note that SITL's own `angle_limit` is the default 60, not the drone's 15.

## 2. The three runs

| Run | Where | What is logged | State |
|---|---|---|---|
| 1 | PX4 SITL, `flight_interface` `px4` backend (#199) | the setpoints PX4 receives and its attitude response | **To do.** The sequence in degrees comes from the mapping in §1.1 |
| 2 | Betaflight 2026.6.2 SITL | the channels sent (`MSP_SET_RAW_RC`, as the ESP) and the channels the FC reports (`MSP_RC`), with times | **Automated:** `drone/tests/sitl/test_sim2real_sequence.py`, in CI's `betaflight-sitl` job and `make test-sitl` |
| 3 | The drone, props off: the sequence sent with `ground_link.py` (mode 1) under the bench exception to REQ-SAF-023 (2026-11-10, #106) | `MSP_RC` over the FC's USB (`msp_check.py --usb rc --log`), on the same laptop clock as the sender, joined by `merge.py` | **To do.** Needs #236 (mask 8) and the sender. Measures **ESP → FC only**, not `flight_interface`: its ESP backend sends only mode 0 (ADR-025 F6, kept by F29). `flight_interface` is measured in run 1 only (BrunoBMFT on #244, 2026-11-30) |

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

1. **Run 3 does not go through `flight_interface`.** Its ESP backend sends every setpoint as mode 0, neutral ([[ADR-025 flight_interface Ground Node|ADR-025]] F6, kept by F29). Decided 2026-11-30 (BrunoBMFT, #244): option (a), the sequence is sent with `ground_link.py` (mode 1) under the bench exception to REQ-SAF-023, and F6 stays as written. So run 3 measures ESP → FC, and `flight_interface` is measured in the PX4 SITL run only.
2. **Degrees ↔ stick units:** agreed 2026-11-30, through Betaflight's own curve (§1.1). It holds for the drone's current rates; a change of `rc_rate`, `srate`, expo, deadband or `angle_limit` changes it, and `sequence.py` must follow.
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
