---
title: FC Data Bench Read
type: test-plan
status: active
date: 2026-12-15
project: SEA autonomous drone
aliases:
  - FC data for VIO
  - "#305 bench plan"
tags:
  - testing
  - bench
  - msp
  - vio
  - safety
---

# FC Data Bench Read

> [!warning] Status: PLAN (2026-12-15, GitHub #305). Props off for every step ([[Safety Rules]] #1). No gateway firmware or protocol change in this plan: any change it suggests needs an ADR first.

Which FC data the ground can get for VIO and for the measured velocity ([[Study Plan v3]] §4.1 B and §5), at what rate and with what delay. The result decides whether option 3 (VIO with the FC IMU) of [[Study Plan v3]] §5 is still possible before the velocity-source decision on 2027-01-08.

---

## 1. What the source already answers (Betaflight 2026.6.2, 2026-12-15)

Read in the `2026.6.2` tag (commit `e0b7bb0`) and agreed with ThiagoTEP on PR #320 (2026-12-15).

| Question | Answer | Where in the source |
|---|---|---|
| Does Betaflight send its own horizontal velocity or position over MSP (option 2)? | **No.** The estimator holds a velocity (cm/s, east/north/up), but only the autopilot, GPS rescue and the nav code read it. No MSP handler does | `flight/position_estimator.h` L34, `msp/msp.c` |
| Any other way out for that velocity? | Only `debug_mode = POSITION_NAV`: `debug[1]` is the estimator velocity on **one** axis (east or north, picked by `gyro_filter_debug_axis`), written only while Position Hold runs | `flight/autopilot_multirotor.c` L1005 |
| Is there a horizontal velocity on the bench, disarmed? | **No.** The estimator fuses X/Y only while armed | `flight/position_estimator.c` L117 (`positionEstimatorWantXYFusion()`) |
| Vertical? | `MSP_ALTITUDE` (109): altitude in cm (u32) and vertical speed in cm/s (`USE_VARIO` is on because of the baro) | `msp/msp.c` L1422 |
| Does the MTF-02P flow reach the ground (option 4)? | Only through `MSP_DEBUG` (254) with `debug_mode = OPTICALFLOW`. `MSP2_SENSOR_OPTICALFLOW` (0x300B) is defined but has no handler; `MSP2_SENSOR_OPTICALFLOW_MT` only goes into the FC | `sensors/opticalflow.c`, `msp/msp_protocol_v2_betaflight.h` L32 |
| What does `MSP_DEBUG` send? | All 8 debug values, int16 (`DEBUG16_VALUE_COUNT = 8`). With `OPTICALFLOW`, all ×1000: 0–1 raw flow X/Y, 2–3 gyro X/Y (rad/s), 4–5 flow minus gyro, 6–7 the low-pass flow Position Hold uses | `build/debug.h` L25, `sensors/opticalflow.c` |
| What does `MSP_RAW_IMU` (102) send? | 9 × int16, all in sensor units (LSB). Accelerometer: aligned, trims removed, low-pass at `acc_lpf_hz` (default 25 Hz), 2048 per g on the ICM-42688-P, 0 until the accelerometer is calibrated. Gyro: the filtered rate divided by the sensor scale, about 16.4 per °/s at 2000 °/s full scale (Betaflight calls it `gyroRateDps`, but it is not in °/s). Magnetometer: 0 (none fitted) | `msp/msp.c` L1223, `sensors/gyro_init.c` L815, `sensors/acceleration.c`, `sensors/acceleration_init.c` L121, `drivers/accgyro/accgyro_spi_icm426xx.c` L328 |
| Attitude | `MSP_ATTITUDE` (108): roll, pitch in 0.1°, yaw in °. `MSP_ATTITUDE_QUATERNION` (167): w, x, y, z × 32767 | `msp/msp.c` L1401, L1407 |
| Timestamps? | **None.** No MSP reply carries an FC time, so the ground stamps each sample when it arrives. That is why the delay has to be measured | `msp/msp.c` |

Two things follow for VIO:
- `MSP_RAW_IMU` gives the **filtered** gyro (step about 0.06 °/s) and an accelerometer behind a 25 Hz low-pass. The filters add delay that a VIO filter has to know about; the raw samples at the gyro rate never leave the FC over MSP.
- Today the gateway does not poll 102, 167 or 254 at all: the allow-list is 1, 99 (ESP only), 101, 105, 108, 110, 119, 200 (`drone/lib/protocol/include/sd/msp.hpp`). The ground gets only `STATE` at 25 Hz with attitude ([[Architecture Document]] §4).

So the bench has to answer the part the source cannot: **how fast the FC answers these requests, and how much room the ESP's UART link has left.**

---

## 2. Set-up and safety

| Item | Value |
|---|---|
| Drone | 2.5" drone, **props off**, on the bench. Battery in only when the ESP must run (the FC USB does not power it, #164) |
| FC firmware | Local build `seame_min1` (2026.6.2 with `RANGEFINDER_MIN_ALT_CM` 10 → 1; PR #320 CHANGELOG). The MSP code is the same as in the cloud build; write the build in every result row. If the team sends the FC back to the cloud build before the run, use that |
| FC settings | As in the latest `diff all` (`serial_update_rate_hz = 500`, mask 8). Take a new `diff all` before the run with `fc_cli.py` |
| `debug_mode` | `NONE` except in steps A3 and C2, where it is `OPTICALFLOW`. Each change: `diff all` before and after and a CHANGELOG entry; back to `NONE` at the end. **Agree the change with ThiagoTEP first** (he owns the PR #320 FC changes, so nobody changes the FC twice) |
| ESP firmware | Steps A, B: the `dev` gateway (sd-gw 0.2.0). Step C: the #320 build (sd-gw 0.3.0), only with ThiagoTEP; flash record per [[ADR-024 OTA Firmware Updates\|ADR-024]], back to the `dev` image at the end |
| Radio | On, finger on SA (disarm). The FC is never armed in this plan |
| Stop at once if | The FC stops answering on USB or UART, `fc=LOST` shows on the ground, the ESP resets, or anything warms up. Power-cycle, write down what happened, file it with the Incident form if the FC hung ([[Safety Rules]] #12) |

> [!danger] Known hazard (PR #320 CHANGELOG L118, 2026-12-03): with `debug_mode` on and `MSP_DEBUG` polled at about 100 Hz over USB, the FC's USB stopped answering until a power cycle. Step A3 starts at 10 Hz and goes up in steps. If the FC hangs, do not run step C2: a hang on the UART would also stop the ESP's RC override, and that is a safety result for PR #320, not just a rate limit.

---

## 3. Steps

### Step A — FC over USB (no ESP in the path)

What the FC itself can answer. Tool: `msp_check.py --usb`.

| Step | What | How | Pass / record |
|---|---|---|---|
| A1 | `MSP_ATTITUDE` (108) and `MSP_RAW_IMU` (102), one at a time | 10, 25, 50, 100, 200 Hz, 2 min each, one request waits for its answer; then `--stream` at the same rates | Answer rate, RTT median / p99 / max, loss |
| A2 | `MSP_ATTITUDE_QUATERNION` (167) and `MSP_ALTITUDE` (109) | 50 and 100 Hz, 2 min each | Same |
| A3 | `MSP_DEBUG` (254) with `debug_mode = OPTICALFLOW` | 10 Hz for **10 min first** (asked by Dot99 on PR #320), then 25, 50, 100 Hz, 2 min each. Move a textured card under the MTF-02P during the run | Same, plus: do values 0–7 change with the card? Does the FC hang, and at which rate? |
| A4 | Units check | Tilt the drone by hand to 90° roll, then turn it at a known rate (a turntable or one slow turn timed with a stopwatch) | Accelerometer reads about 2048 on the down axis (not 0: if it reads 0 the accelerometer is not calibrated); gyro ≈ 16.4 × the turn rate in °/s (confirms the scale); write down `acc_lpf_hz` from the `diff all`; attitude matches the tilt. Signs as on 2026-12-14: roll + = right side down, pitch + = nose down |

Tool: `msp_check.py --usb ping --cmd <imu|attitude|altitude|quaternion|debug> --rate R --duration 120 --csv fc305_A1_imu_R.csv` (added for #305; add `--stream` for the streamed runs). Without `--stream` the CSV keeps every decoded answer, which A3 and A4 need (`drone/tools/bench/COMMANDS.md`).

### Step B — what the ground gets today through the ESP

The baseline: `dev` gateway, no change. Tool: `ground_link.py`, neutral setpoints at 50 Hz, mask 8, FC disarmed.

| Step | What | How | Pass / record |
|---|---|---|---|
| B1 | `STATE` at the ground | 10 min | `STATE` per second, interval median / p99 / max, longest gap |
| B2 | Attitude age | Same run: tilt the drone by hand a few times | Time from the tilt seen in Betaflight Configurator (USB, if the port is free) or a video of the drone next to the ground screen, to the change in `STATE` — a first rough delay. The careful video ↔ FC offset is the week 2 run ([[Study Plan v3]] §4.2 B) |
| B3 | ESP link load | Same run: the ESP's link log (#252 method) | MSP requests per second, RC frames per second (expected 50, none replaced at 500 Hz), oldest reply |

Tool: `ground_link.py --state-csv fc305_B1_state.csv` (added for #305) logs every `STATE` with its arrival time on the PC, the ESP's `seq` and `t_send_us`, and the attitude. It also logs every `FC_HEALTH` (column `type`), because `STATE` and `FC_HEALTH` share one UDP `seq` counter (`drone/lib/protocol/src/link.cpp`): a gap in `seq` across all rows is a lost frame, a gap in `STATE` rows alone is not. The rate and interval come from the arrival times, and Wi-Fi jitter from arrival time against `t_send_us`. Two limits: `t_send_us` is the ESP's 32-bit µs clock and wraps about every 71.6 min after the ESP boots (unwrap it), and the arrival time is when the tool read the frame, so frames read in one batch get almost the same time. Use a new file name per run: the tool overwrites an existing file.

### Step C — the #320 polls (with ThiagoTEP)

PR #320's gateway (sd-gw 0.3.0) adds 5 polls at 10 Hz, among them `MSP_DEBUG` and `MSP_SONAR_ALTITUDE`. Its reply delay and the real RC rate with them are not measured yet (ThiagoTEP, PR #320, 2026-12-15). Measuring them here covers both #305 and the PR #320 bench list. FC mask stays **8**: this step does not test mask 111 or the HOLD failsafe.

| Step | What | How | Pass / record |
|---|---|---|---|
| C1 | Link load with the 5 new polls, `debug_mode = NONE` | 10 min, as B3 | RC frames per second (50, none replaced), MSP requests per second, oldest reply, `fc=LOST` count (0) |
| C2 | Flow at the ground, `debug_mode = OPTICALFLOW` | 10 min, card under the MTF-02P. **Only if A3 showed no hang at 10 Hz** | `FC_TELEMETRY` rate at the ground, debug values plausible and changing, RC as C1 |
| C3 | 250 ms link failsafe still holds | `ground_link.py` key `s`, 5 times | `LINK_FAILSAFE_ENTERED` within 250–275 ms of the last `SETPOINT`, as the 8 runs before (253–274 ms, [[Architecture Document]] §4) |

### Step D — would 100 Hz IMU fit through the ESP? (on paper, from A–C)

No firmware change. The numbers from A–C go into this estimate; the bench only gives the inputs.

Worked example with the expected values (to be replaced by the measured ones). UART4 runs at 115 200 baud, 10 bits per byte, so about 11.5 bytes per ms:

| Exchange | Bytes (request + reply) | On the wire | Wait for the FC's SERIAL pass at 500 Hz (average) | Total |
|---|---|---|---|---|
| `MSP_RAW_IMU` | 6 + 24 = 30 | 30 / 11.5 ≈ 2.6 ms | about 1 ms | ≈ 3.6 ms |
| `MSP_SET_RAW_RC` | 22 + 6 = 28 | ≈ 2.4 ms | about 1 ms | ≈ 3.4 ms |

With one request in flight: RC at 50 Hz takes 50 × 3.4 ≈ 170 ms of each second. Today's 37 polls/s take about 37 × 3 ≈ 110 ms. 102 at 100 Hz would add 100 × 3.6 ≈ 360 ms. Total ≈ 640 ms per second, so it fits on paper with about a third left, **before** the ESP's own loop time, the #320 polls and the Wi-Fi side (100 more UDP packets per second, or batches). The measured RTTs from A1 and the request rates from B3 / C1 replace these guesses.

**Decision point (after A–D):**
- If the estimate fits with margin: propose a bench-only test build that polls 102 at 50 and 100 Hz, to measure it for real (new issue, team OK, flash record; any new message on the link needs an ADR first).
- If it does not fit, or the FC hangs in A3: §5 option 3 uses the camera with a coarse IMU or none, as [[Study Plan v3]] §6 already plans.

---

## 4. Results

To fill in during the run. One row per step and rate. Logs go to `results/`, named `fc305_<step>_<rate>_<date>.csv`.

| Step | Rate | FC build | Answer rate | RTT median / p99 / max (ms) | Loss | Notes |
|---|---|---|---|---|---|---|
| A1 108 | | | | | | |
| A1 102 | | | | | | |
| A2 167 | | | | | | |
| A2 109 | | | | | | |
| A3 254 | | | | | | |
| B1–B3 | 25 Hz `STATE` | | | | | |
| C1–C3 | | | | | | |

Then: the answers go into [[Open Questions]] §2 (Module 2) and [[Study Plan v3]] §5, and a short result comment on #305 and PR #320.

### 4.1 SITL dry run (2026-12-15) — a rehearsal, not a result

Step A run against Betaflight 2026.6.2 SITL on a laptop (built from the `2026.6.2` tag), through `socat` (a fake serial port to SITL's TCP 5761) with the same `msp_check.py --usb --fc-port … ping --cmd …` commands, 15 s per run (60 s for debug at 10 Hz). **The timings say nothing about the drone**: SITL runs over TCP on a PC, has no USB port, no real IMU and no flow sensor.

What it confirmed:
- Every new read answers and decodes, with the sizes read in the source: `MSP_RAW_IMU` 18 bytes, `MSP_ATTITUDE` 6, `MSP_ATTITUDE_QUATERNION` 8, `MSP_ALTITUDE` 6, `MSP_DEBUG` 16. No reply fell back to raw.
- `set debug_mode = OPTICALFLOW` loads. Without a flow sensor the 8 debug values stay 0, as expected.
- **The FC's reply rate follows `serial_update_rate_hz`**, as [[Verified Facts and Sources]] §2 says. At SITL's default 100 Hz, `--stream` at 200 requests/s lost 49.8 % (about 100 answers/s) and the queue pushed the RTT to 400–500 ms. With `serial_update_rate_hz = 500`, as on the drone, the same run lost nothing.

What it changes in the plan:
- **One-at-a-time `ping` cannot go faster than 1 / RTT.** In SITL the RTT was about 11 ms, so every run asked for 100 or 200 Hz reached only about 89 requests/s. On the drone, read the `effective_rate_hz` in the analytics file: a one-at-a-time run above 1 / RTT measures the RTT, not the rate. Use `--stream` for the rate.
- **The tool itself sends at most about 165 requests/s with `--stream`** on this laptop: runs asked for 200 and 400 reached 165, and at 600 the tool fell behind (23 % "lost" while SITL at 500 Hz kept up at lower rates). So step A cannot test 200 Hz or more with this tool as it is. 100 Hz, the rate VIO needs, is within reach. Finding the FC's real reply cap above 165/s would need a faster sender.
- At `--stream` 100 Hz the tool reached about 95 requests/s. Write down the effective rate, not the rate asked for.

Logs (not in Git): the CSVs of this run stayed on the laptop that ran it.

---

## 5. Related pages

[[Study Plan v3]] §4.1, §5 · [[Open Questions]] §2 · [[ESP Bench Test Plan]] · [[Architecture Document]] §4 · [[ADR-009 ESP to FC Link|ADR-009]] · [[ADR-016 Flow Sensor Path|ADR-016]] · [[ADR-024 OTA Firmware Updates|ADR-024]] · [[Safety Rules]]

## 6. Glossary

| Term | Meaning |
| --- | --- |
| **MSP** | MultiWii Serial Protocol: the request / reply protocol the ESP uses to talk to Betaflight on UART4. |
| **RTT** | Round-trip time: from sending a request to getting its answer. |
| **SERIAL task** | The Betaflight task that reads and answers MSP; it runs `serial_update_rate_hz` times a second (500 on the drone). |
| **`debug_mode`** | A Betaflight setting that picks which internal values fill the 8 debug slots read by `MSP_DEBUG` and the blackbox. Only one mode at a time. |
| **VIO** | Visual-inertial odometry: position and velocity from camera images and an IMU together. |
| **IMU** | Inertial measurement unit: the accelerometer and gyro on the FC (ICM-42688-P). |
| **Props off** | Propellers removed for every bench test ([[Safety Rules]] #1). |
| **`seame_min1`** | The team's local Betaflight 2026.6.2 build with one line changed (`RANGEFINDER_MIN_ALT_CM` 1 instead of 10); a proposal, not an accepted decision yet. |
