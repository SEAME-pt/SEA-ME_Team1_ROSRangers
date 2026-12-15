---
title: Sim-to-Real Report (Module 1)
type: report
status: accepted
date: 2026-11-30
updated: 2026-12-09
project: SEA autonomous drone
aliases:
  - Sim-to-Real
tags:
  - deliverable
  - simulation
  - module-1
---

# Sim-to-Real Report (Module 1)

> [!info] Status: accepted for Module 1 (2026-12-07). Run 2 (Betaflight SITL) is automated and passed (§4). The degrees ↔ stick units mapping (§1.1) and run 3's path (§5) were decided on 2026-11-30. Runs 1 (PX4 SITL) and 3 (the drone, props off, yaw only) ran on 2026-12-02 (§4); the ground → ESP cross-check and the yaw sign were added on 2026-12-07. Not measured: how the drone flies, which waits for the cage (#239, #240); roll and pitch on the drone (yaw only until #104); the drone's ELRS packet rate against run 2's 50 Hz test receiver (§4); and Betaflight's curve (#281). Due 2026-12-11 (#244, REQ-SYS-002).

Module 1 asks for "the same commanded motion in simulation and on hardware, with the measured difference". There are no props-on flights until the flight cage is set up (#239), so the hardware side is props off and measures the **command path**, where [[ADR-019 Sim Backends|ADR-019]] says the gap is largest: PX4 takes attitude setpoints, Betaflight takes stick values.

## 1. The command sequence

One fixed script for every run: `drone/tools/sim2real/sequence.py`.

| Part | Steps |
|---|---|
| Start | level 2 s |
| Each of roll, pitch, yaw rate | +300, level, −300, level, +1000, level, −1000, level: each move held 1 s, each level 0.5 s |
| End | level 2 s |

22 s in all, at 50 Hz (the `SETPOINT` rate). Values are SETPOINT mode 1 stick units (−1000…1000, [[Protocol Spec v0]] §3). Throttle is not commanded: mask 11 ([[ADR-010 MSP Override|ADR-010]] stage 2) leaves it with the pilot for now, until the [[ADR-010 MSP Override|ADR-010]] throttle stage (proposed mask 12, update 2026-12-09) passes #134 and #200. The channel values the ESP sends for each step come from the same `setpoint_to_rc()` as the gateway's Python twin (ADR-007): +300 → 1650 µs, −1000 → 1000 µs.

### 1.1 Stick units ↔ degrees on the drone

Agreed on #244 on 2026-11-30 (BrunoBMFT): full stick is `angle_limit` (15°) for roll and pitch, and the full-stick rate for yaw. Betaflight 2026.6.2 does **not** map the stick linearly, though. It passes the deflection `d` (−1…1, 500 µs from the centre) through its ACTUAL rate curve, and in ANGLE mode it scales the angle target with the same curve:

- `rate(d) = 70·d + 600·d·|d|` °/s (`fc/rc.c` `applyActualRates`, expo 0)
- `angle(d) = angle_limit × rate(d) / 670` (`flight/pid.c` `pidLevel`)

The drone's values: `angle_limit = 15` (the baseline `diff_all_2026-11-27_145012.txt`). That file has no rate lines in `rateprofile 0` (only throttle settings), so the drone runs Betaflight 2026.6.2's default rates, the same values read in Betaflight SITL on 2026-11-30: ACTUAL, centre 70 °/s (`rc_rate` 7), max 670 °/s (`srate` 67), expo 0, deadband 0. The functions are in `drone/tools/sim2real/sequence.py` (`angle_deg`, `yaw_rate_dps` and their inverses), with unit tests.

| Stick units | µs | Roll / pitch target | Yaw rate |
|---|---|---|---|
| 2 (one µs) | 1501 | 0.003° | 0.14 °/s |
| 222 | 1611 | 1.0° | **45 °/s: the guard's yaw cap** |
| 300 | 1650 | **1.7°** (not 4.5°) | 75 °/s |
| 555 | 1777 | **5.0°** | 223 °/s |
| 1000 | 2000 | 15° | 670 °/s |

- **Resolution:** the ESP maps 2 stick units to 1 µs (`v / 2`). Near the centre one µs is 0.14 °/s of yaw and 0.003° of angle; at the 45 °/s cap it is about 0.68 °/s of yaw.
- **The guard's yaw cap** (45 °/s, `guard.py`) is about ±222 units, not ±67 as a linear mapping would give.
- **Checked, not measured:** the ACTUAL curve above was **checked against the Betaflight 2026.6.2 source and the settings read from SITL, not measured**. Betaflight SITL reaches no attitude or rate to compare: its accelerometer is off (`override.cli`) and no physics simulator is attached. Run 1 doesn't check this curve either: PX4 uses its own mapping, and run 1 only shows that the values arrived. Measuring the curve (a SITL with a physics feed, or the drone in the cage) is left for after Module 1 (#281); for Module 1 the source and settings check is enough (BrunoBMFT, #244, 2026-12-04). Note that SITL's own `angle_limit` is the default 60, not the drone's 15.

## 2. The three runs

| Run | Where | What is logged | State |
|---|---|---|---|
| 1 | PX4 SITL, `flight_interface` `px4` backend (#199) | the setpoints PX4 receives and its attitude response | **Done 2026-12-02** (§4), two runs on a laptop, not in CI. The sequence in degrees comes from the mapping in §1.1. The sender: `make sim-sequence` (in `drone/ground/`). It writes the steps in degrees (`drone/tools/sim2real/run1_steps.py`), then sends them at 50 Hz on `/control/attitude_setpoint` with the controller and `mission_node` stopped, mask 15 and the hover throttle. It logs what `flight_interface` sends PX4 (`/fmu/in/vehicle_attitude_setpoint_v1`) and the drone's answer (`/fmu/out/vehicle_odometry`) to `logs/sim-sequence/<start time>/`. The guard caps the yaw rate at 45 °/s (ADR-025 C1.4, clamped by F18), so the four yaw steps (75 and 670 °/s on the drone's curve) reach PX4 as ±45 °/s |
| 2 | Betaflight 2026.6.2 SITL (since 2026-12-15 with a one-line scheduler fix, #328) | the channels sent (`MSP_SET_RAW_RC`, as the ESP) and the channels the FC reports (`MSP_RC`), with times | **Automated:** `drone/tests/sitl/test_sim2real_sequence.py`, in CI's `betaflight-sitl` job and `make test-sitl` |
| 3 | The drone, props off: the sequence sent with `ground_link.py` (mode 1). It complies with REQ-SAF-023: the operator sends `ARM_CONTROL_REQUEST` (`a`), `p` never does | `MSP_RC` over the FC's USB (`msp_check.py --usb rc --log`, `--rate 50`), on the same laptop clock as the sender; `analyze.py --reads` times each step against those readings | **Done 2026-12-02, yaw only** (§4). #236 (mask 8, SD on AUX4) is set up on the drone since 2026-12-02 (#236; its settings are in the Betaflight CHANGELOG and `diff_all_2026-12-03_175812.txt`, which came with #271; the ADR-010 entry comes with #236's PR). The sender: `ground_link.py`'s key `p` plays the whole sequence, yaw included, in mode 1, only while the ESP is `STREAMING`, and writes each send to a new `sends_<date>_<time>.csv` (`drone/tools/sim2real/player.py`). **With mask 8 only yaw reaches the FC**, so run 3 compares yaw only (`analyze.py --axes yaw`): 8 changes, the 4 yaw steps and their 4 returns to level; decided 2026-12-04 (BrunoBMFT, safety pilot, #244): run 3 stays yaw only, with no mask 11 on the bench for this report; more axes go through #104. Measures **ESP → FC only**, not `flight_interface`: its ESP backend sends only mode 0 (ADR-025 F6, kept by F29). `flight_interface` is measured in run 1 only (BrunoBMFT on #244, 2026-11-30) |

## 3. How it is measured

- **Command → FC latency:** for each step that changes what the FC shows, the time from its first send to the first `MSP_RC` reading that shows its values (median and max; the nearest-rank p99 equals the max below 100 steps). Steps that send what the FC already shows (`level start` after a neutral wait, `level end` after a level) are left out: theirs would only be the readback time (#263 review).
- **Send rate and loss:** setpoints sent per second, and sends with no reading.
- **Channel values:** the value the FC shows for each step, simulation against hardware.
- **Not on the ESP's own timing:** the drone run reads `MSP_RC` over USB, which slowed the UART4 replies in #123 (case B in its description: median RTT 25 → 147 ms with the Configurator polling over USB), and USB and the ESP share the FC's SERIAL task (100 Hz, #252). Run 3 needs `msp_check.py --usb rc --rate 50`: the default 5 Hz would leave about 90 % of the sends without a reading, and the 50 Hz poll itself loads that SERIAL task. The rate used is written next to the run 3 numbers.

Logs: CSV, one row per setpoint (`t_send_s`, `step`, `cmd_*`, `t_read_s`, `rc_*`). `drone/tools/sim2real/analyze.py <log> [--plot out.png]` prints the numbers and draws sent against read back per axis. On the drone the sender and the reader are two programs on the same laptop: `msp_check.py --usb rc --log` logs each `MSP_RC` answer with `time.monotonic()` and its round trip (`rtt_s`), polling on a fixed grid at `--rate`, and `analyze.py sends_<date>_<time>.csv --reads reads.csv` times each step against those raw readings: the first reading at or after the step's first send that shows its values. A step is left out when the FC already showed its values in the last reading before it (#263 review, points 4 and 5). A send without a reading before the next send means the USB poll did not come between them, not a lost frame. `merge.py` still makes one file with one reading per send, for reading the log by eye.

## 4. Results

### Run 2: Betaflight SITL

Runs of `drone/tests/sitl/test_sim2real_sequence.py` (Betaflight 2026.6.2 SITL with `override.cli`, mask 11). Latency over the **24 steps that change the command**; `level start` and `level end` send what the FC already shows and are left out (#263 review). With fewer than 100 steps the nearest-rank p99 is the max, so only the max is given.

| | 2026-12-02 local, run A | 2026-12-02 local, run B | 2026-11-30 CI (`betaflight-sitl`) |
|---|---|---|---|
| Changed steps that reached the FC | 24 of 24 | 24 of 24 | 26 of 26 (before the fix: every step counted) |
| Command → FC latency, median / max | 21.0 / 42.1 ms | 41.6 / 41.9 ms | 40.8 / 41.5 ms |
| Setpoints sent / without a reading | 1,100 / 0 | 1,100 / 0 | 1,100 / 0 |
| Send rate | 47.6 Hz | 47.8 Hz | 48.4 Hz |
| Throttle | the pilot's 1100 µs throughout (never set over MSP, mask 11) | same | same |

- **What the latency is made of** (ThiagoTEP, #263 review, from the 2026.6.2 source): an MSP Override value reaches the FC's channels only when the RX channels are processed, which happens when a frame from the **main receiver** arrives (`rx/rx.c`, `rx/msp_override.c`). An MSP frame triggers it only with `msp_override_failsafe = ON`, and ours is OFF. In SITL the main receiver is the test's `Radio` thread, about every 20 ms and free-running against the sender. So the latency is mostly **the wait for the next radio frame (0–20 ms)**, plus the RX task, plus the SERIAL pass that answers `MSP_RC`. The phase between the two free-running 50 Hz loops sets whether a run lands on about 21 or 41 ms: run B on 41 ms, run A on a mix.
- **Not comparable with run 3 as they are:** on the drone that wait is set by the ELRS packet rate, not by a 50 Hz test thread. Run 3's numbers should be read against the drone's ELRS packet rate, which was not recorded on 2026-12-02.
- The latency includes the readback, so it is an upper bound for the FC taking the value.
- The send rate is under 50 Hz because each tick sends `MSP_SET_RAW_RC` and then waits for the `MSP_RC` answer: about 21 ms a tick. That SITL answers MSP once per pass of its 100 Hz SERIAL task, as the drone does (#252), is the likely explanation; it was not measured on its own.

On `dev`: CI run [47804523265](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/actions/runs/47804523265) (`b05edc8`, 2026-12-07), `betaflight-sitl` green: command → FC median **40.7 ms**, max **50.8 ms** over the 24 steps that change the command. The plot is the run's artifact `sim2real-bf-sitl`.

### Run 1: PX4 SITL

`make sim-sequence`, PX4 v1.17 SITL, mask 15, hover throttle 0.73, on a laptop (not in CI). Two runs on 2026-12-02: A, before the #267 review, and B, with the review's checks (the value PX4 got, the response window to the next change on the same axis). B's summary is [`sim2real/run1_summary_2026-12-02_16-16-53.txt`](sim2real/run1_summary_2026-12-02_16-16-53.txt). Both passed 3 of 3 checks.

| | Run A (14:49) | Run B (16:16) |
|---|---|---|
| Send rate | 50.0 Hz, 1,100 sends | 50.0 Hz, 1,100 sends |
| Changes that reached PX4 | 24 of 24 | 24 of 24, **each with the expected value** (within 0.1) |
| Setpoint → PX4's input (`/control/attitude_setpoint` → `/fmu/in/vehicle_attitude_setpoint_v1`, through `flight_interface`), median / max | 6.0 / 7.5 ms | 3.1 / 4.6 ms |
| Setpoint → the drone at 90 % of the new value (`/fmu/out/vehicle_odometry`; includes the line above), median / max | 427.7 / 523.4 ms | 424.1 / 533.8 ms |
| PX4's height estimate during the sequence | 0.83 to 7.8 m | 1.02 to 7.42 m |

- **Setpoint → PX4 depends on the phase:** `flight_interface` sends to PX4 from its own 50 Hz timer, not when a setpoint arrives, so the time is at most one 20 ms tick plus transport, and it changes from run to run (6.0 ms in A, 3.1 ms in B).
- **Roll and pitch:** PX4 got ±1.68° and ±15°, as §1.1 says (run B's "PX4 got" column). The time to 90 % is about the same for 1.68° and 15° (run B: roll 394–466 ms, pitch 454–534 ms), so it is how fast PX4's attitude loop settles in SITL, not a limit that the big steps hit.
- **Yaw:** the guard caps the yaw rate at 45 °/s (ADR-025 C1.4, clamped by F18), so PX4 got ±45 °/s for all four yaw steps (75 and 670 °/s on the drone's curve): run 1 cannot tell the small yaw step from the full one. The yaw response is 153–374 ms (run B).
- **Sign of yaw:** stick + turns right (clockwise seen from above), as Betaflight does, so the sequence's yaw +300 is −45 °/s in `/control/attitude_setpoint`'s signs (+ = turn left). Agreed on #244 on 2026-12-07 as the SETPOINT (wire) convention, now in [[Protocol Spec v0]] §5 (v1.6.4): SETPOINT yaw + = clockwise. The ROS signs on `/control/attitude_setpoint` are not settled by this (BrunoBMFT).
- **Height is not held:** the throttle is fixed at the hover value during the sequence and nothing closes the loop on height. In run A PX4's height estimate went from 1.7 m to 2.3 m in the roll steps, down to 0.83 m in the ±15° pitch steps (a tilted drone loses lift), then up to 7.8 m by the end; run B went from 1.02 to 7.42 m. Only the simulation sees this: on the drone the pilot keeps the throttle for now (masks 8 and 11), until the ADR-010 throttle stage (#236). Once the ground owns the throttle, height needs a closed loop, not a fixed hover value.
- **Not measured here:** the drone's own latency (run 3), and the difference between SITL's and the drone's attitude loop; the times above are PX4's, not Betaflight's.

### Run 3: the drone, props off

2026-12-02, on the bench: props off, FC disarmed (SA off), safety pilot at the radio, SD in the ground-control position, mask 8 (#236; its settings are in the Betaflight CHANGELOG and `diff_all_2026-12-03_175812.txt`), FC at `serial_update_rate_hz` 100 (the setting at the time; 500 from 2026-12-04, #252), ESP firmware `sd-gw 0.2.0`. `ground_link.py` key `p` sent the sequence at 50.0 Hz (1,100 sends); `msp_check.py --usb rc --rate 50` read `MSP_RC` over the FC's USB on the same laptop clock. Analysed with `analyze.py <sends> --reads <reads> --axes yaw --plot run3.png` (the files: [`sim2real/run3_sends_2026-12-02_152045.csv`](sim2real/run3_sends_2026-12-02_152045.csv), [`sim2real/run3_reads_2026-12-02.csv`](sim2real/run3_reads_2026-12-02.csv), the plot [`sim2real/run3_2026-12-02.png`](sim2real/run3_2026-12-02.png)).

| Change | Sent (µs) | FC read (µs) | Command → FC |
|---|---|---|---|
| yaw +300 | 1650 | 1650 | 61.2 ms |
| level | 1500 | 1500 | 65.9 ms |
| yaw −300 | 1350 | 1350 | 93.1 ms |
| level | 1500 | 1500 | 69.6 ms |
| yaw +1000 | 2000 | 2000 | 76.6 ms |
| level | 1500 | 1500 | 70.5 ms |
| yaw −1000 | 1000 | 1000 | 80.0 ms |
| level | 1500 | 1500 | 75.5 ms |

- **All 8 yaw changes reached the FC with the exact value sent**: median **73.0 ms**, max **93.1 ms**. The ESP's stick mapping is exact on the drone. With 8 changes, the nearest-rank p99 equals the max, so only the max is given.
- **Mask 8 holds:** roll and pitch were sent too (±300 and ±1000), and the FC kept the radio's 1500 µs on both throughout.
- **What is analysed:** only the first play of the sequence (`run3_sends_2026-12-02_152045.csv`). The log also shows a second play from 44.4 s (`run3_sends_2026-12-02_152119.csv`, not analysed, not committed), and the session ended with `k` (sockets closed, no BYE) with override still ON, not with the stop order of "Next run 3" below. From 27.5 s to the end of the log the FC's `flags` show bit `0x00000080`, `ARMING_DISABLED_THROTTLE` (`1 << 7` in `src/main/fc/runtime_config.h` at Betaflight tag `2026.6.2`; `FC_HEALTH.flags` is the FC's arming-disable flags, checked by ThiagoTEP on #285): the radio's throttle was off its low position, in the middle of the analysed play. With mask 8 the throttle is the radio's, the FC stayed disarmed and the props were off, so the yaw latency is unaffected. Next time, keep the throttle low during a props-off run.
- **What the 73 ms covers:** ground → ESP over Wi-Fi (UDP), the ESP's `MSP_SET_RAW_RC`, the FC's SERIAL task at 100 Hz (#252), the wait for the next ELRS frame (run 2's note above), and the readback over USB. The USB reads came at 45.7 Hz during the sequence (1,004 reads), round trip 12.8 ms median (24.5 ms max), so a value is seen up to about one read period (22 ms) late: the numbers are an upper bound. The ELRS packet rate was not recorded.
- **Against the simulators:** Betaflight SITL (run 2) 21–51 ms (local runs and the CI runs, max 50.8 ms on `dev` on 2026-12-07), with no Wi-Fi, no ESP and a 50 Hz test receiver; PX4 SITL (run 1) median 3–6 ms, max 7.5 ms to PX4's input (one 50 Hz tick at most). The drone's command path is about 30–50 ms slower than Betaflight SITL's at the median (about 30 ms against the CI runs: 73 ms against about 41 ms).
- 104 of the 1,100 sends have no reading of their own (reads at 45.7 Hz against sends at 50 Hz); no change was missed.
- **Ground → ESP cross-check (#219 logs and `FC_HEALTH`, 2026-12-07):** the 73 ms is consistent with its parts.
  - *Ground → ESP (Wi-Fi, UDP):* the absolute one-way delay needs a shared clock and is not measured. #30's round trip next to the drone (median 12.2–12.5 ms) includes the FC's MSP reply (5.9 ms median inside ESP + FC, #30, 2026-10-23), so one way is about (12.3 − 5.9) / 2 ≈ **3 ms**, at most about 6 ms. On top of that comes the variation: the #219 S1-09 re-run (2026-11-25, cage distance, 3 runs, about 130,000 SETPOINTs, `late_log.py analyze`) gives the delay above the fastest frame as median 5.2–11.7 ms, p99 26–42 ms, max 64–78 ms. Run 1 also had three stalls, whose 23 refused frames were all at least 211 ms late (16 in a 215–456 ms burst, 5 after a 271 ms stall, 2 after a 230 ms stall; #219 correction of 2026-11-26). Run 3 was next to the drone, so its share is probably at the low end.
  - *ESP → FC (UART, MSP):* `FC_HEALTH` in run 3's own log ([`sim2real/run3_2026-12-02.log`](sim2real/run3_2026-12-02.log), 98 samples while `STREAMING`, 49 s: the whole streaming window, both plays): FC alive throughout, no new timeouts (the counter stays at 12, from before the session) and 0 errors, MSP reply median 10 ms (max 21), 49.4 requests a second, RC written 45.7 a second with 8.7 % replaced by a newer frame before sending (214 of 2,470), a little above #123's 7.2–7.4 %. (RC 45.7/s comes from the `FC_HEALTH` counters; the USB reads, from the reads CSV, also run at 45.7 Hz during the sequence: two separate measurements that happen to agree.) Status age median 184 ms (max 322) and attitude median 3.3 s: the #252 starvation at 100 Hz, fixed by the FC at 500 Hz since 2026-12-04.
  - *Sum:* Wi-Fi about 3 ms (plus its variation), the wait for the ESP's MSP slot about 10–20 ms, the FC's SERIAL pass 0–10 ms, the next ELRS frame 0–4 ms (assumed 250 Hz: the radio's CRSF setting in [[ADR-023 ELRS Firmware Version and Regulatory Domain|ADR-023]]; the receiver's packet rate was not recorded), then the USB readback (a poll every 22 ms, round trip 12.8 ms). At the low ends that is about 20 ms; at the high ends, with the Wi-Fi median variation, about 80 ms. The two bracket the measured 73 ms median. The 93 ms max is about 20 ms above the median, within the Wi-Fi p99 variation (26–42 ms) and the SERIAL and USB waits; with 8 changes its cause can't be pinned down.
- **A first try the same day measured nothing:** MSP Override stayed `OFF` (`ground_link.py` showed `override=OFF` throughout) because SD was in the pilot position (LED on); the ground-control position is LED off (#236, 2026-12-02). The FC kept the radio's sticks, as it should. In the run above, SD was already in the ground-control position before the ESP was `STREAMING`; the plan says only after `STREAMING` ([[Safety Rules]] #6). Nothing reached the FC early (with no ground values, Betaflight uses the radio's), but the order is to be kept next time.
- **Not measured:** roll and pitch on the drone (run 3 is yaw only, BrunoBMFT on #244, 2026-12-04; more axes go through #104); how the drone moves (props off; the cage, #239, #240).
- **Next run 3, the order of steps** (Safety Rules #6; BrunoBMFT on #244, 2026-12-04, after SD went over too early on 2026-12-02):
  1. Props off, FC disarmed (SA off), safety pilot at the radio, **SD in the pilot position (LED on)**.
  2. Start the reads: `msp_check.py --usb rc --rate 50 --log <reads>.csv` (a new file name per try).
  3. `ground_link.py --mask 8 --sends-log <sends>.csv` (mask 8 written out: run 3 is yaw only): `n`, wait 2 s, `a`.
  4. **Wait until `ground_link.py` shows `STREAMING`, then move SD to ground control (LED off).** Check `override=ON` in the status line.
  5. `p` (the sequence, 22 s). When it ends, `n` (neutral sticks; it also stops the sequence), then **SD back to the pilot position (LED on)**, then `b` (BYE). Not `s`: that key fakes a link loss and would end the run in the ESP's 250 ms failsafe.

### Position hold in SITL (REQ-NAV-001)

`make sim-hold` (#199): latest result 3 of 3 on 2026-11-27, with the review fixes (13 of 13 checks each; the hold at most 0.207 m horizontally and 0.050 m vertically from the start point). Earlier: 3 of 3 on 2026-11-24 (at most 0.19 m and 0.08 m) and on 2026-11-26 after the neutral phase was added (12 of 12 checks each); details in [[PX4 SITL Setup]] §7.5 and [[07 Controller Node]].

## 5. Open decisions and limits

1. **Run 3 does not go through `flight_interface`.** Its ESP backend sends every setpoint as mode 0, neutral ([[ADR-025 flight_interface Ground Node|ADR-025]] F6, kept by F29). Decided 2026-11-30 (BrunoBMFT, #244): option (a), the sequence is sent with `ground_link.py` (mode 1), and F6 stays as written. This needs no exception to REQ-SAF-023: the operator sends the ARM (`a`), and `p` never does (#265 review: the 2026-11-10 bench exception covers only the automated HIL tests, with no real FC). So run 3 measures ESP → FC, and `flight_interface` is measured in the PX4 SITL run only.
2. **Degrees ↔ stick units:** agreed 2026-11-30, through Betaflight's own curve (§1.1). It holds for the drone's current rates; a change of `rc_rate`, `srate`, expo, deadband or `angle_limit` changes it, and `sequence.py` must follow.
3. **Not measured, and why:** how the drone flies (position hold in the cage, REQ-NAV-002) waits for the cage (#239, #240). If #240 runs before 2026-12-11, its numbers are added.
4. **REQ-SYS-002 against this report (2026-12-02):** [[Requirements]] has REQ-SYS-002 verified in "SITL + cage". With no props-on flight until the cage is set up (#239, team decision 2026-11-26), the hardware side here is the props-off bench run 3 instead of the cage. The cage part follows when #240 runs.
5. **Run 3 safety** ([[Safety Rules]]): props off, and the FC stays disarmed (SA off); MSP Override on the bench only, props off (Safety Rules #14); the trained safety pilot is at the radio, because a PC sends through the bridge (Safety Rules #18); SD is in the ground-control position (#236), and only once the ESP is `STREAMING`. The ESP ARM (`ARM_CONTROL_REQUEST`) is the operator's (`a`): `p` never sends it. Not kept in run 3 on 2026-12-02: SD went to ground control before `STREAMING` (§4, and #244).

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
| **Mask** | `msp_override_channels_mask`: which channels MSP Override may set (8 = yaw, 11 = roll, pitch, yaw, 15 = the same plus throttle; in run 1, the axes the ground owns in `flight_interface`). |
| **ACTUAL rates** | Betaflight's rate curve type: a centre sensitivity and a max rate (here 70 and 670 °/s); the stick maps to a rate through it. |
| **Deflection** | The stick's position as −1…1 (500 µs either side of 1500 µs). |
| **`MSP_SET_RAW_RC`** | MSP command the ESP sends with the RC channel values (1000–2000 µs) the FC uses under MSP Override. |
| **Takeover switch** | The radio switch SD (AUX4 since #236, 2026-12-02): pilot position = radio only; ground-control position = MSP Override may apply ([[ADR-010 MSP Override\|ADR-010]]). |
| **Sends log** | The CSV the run 3 sender writes, one row per SETPOINT sent: time, step and channels (`sends_<date>_<time>.csv`). |
| **ESP ARM** | `ARM_CONTROL_REQUEST` from the ground: it lets the ESP stream ground values (STREAMING). It does not arm the FC, which stays disarmed on the bench. |
| **Main receiver** | The FC's radio receiver (ELRS on the drone, the test's UDP radio in SITL); its frames are when MSP Override values reach the channels. |
| **F6** | The ADR-025 rule that the ESP backend sends only neutral (mode 0) until the controller can drive the drone. |
| **Guard caps** | `flight_interface`'s limits on every setpoint (ADR-025 C1.4, clamped by F18): tilt 15°, yaw rate 45 °/s. A larger value is clamped to the cap. |
| **Time to 90 %** | Run 1's response time: from the step's first send until the drone's measured angle or rate is 90 % of the way to the new value. |
| **Nearest-rank p99** | The 99th percentile taken as a real sample: sort the N values and take the one at rank ⌈0.99 × N⌉. Below 100 samples that rank is N, so the p99 is the max (8 steps: rank ⌈7.92⌉ = 8, the max). |
| **CRSF** | Crossfire serial protocol: the link between the ELRS receiver and the FC. Its frame rate follows the ELRS packet rate (250 Hz assumed here, [[ADR-023 ELRS Firmware Version and Regulatory Domain\|ADR-023]]). |
| **Arming-disable flags** | Betaflight's bit field of reasons the FC refuses to arm (for example `0x80`, `ARMING_DISABLED_THROTTLE`: the throttle is not low). The ESP reports it in `FC_HEALTH.flags`. |
