# PC → ESP link diagnosis, 2026-12-17 (#236)

Why: on 2026-12-16 a props-off `pc_hold.py` take-off ended in `LINK_FAILSAFE`. Before
it, the ESP had reported `SETPOINT_STALE` (no SETPOINT for more than 150 ms) about
once every 2 s while streaming (`results/pc_hold_2026-12-16_174748.log`, not in the
repo). These runs locate where the SETPOINTs are held up.

Setup for every run: drone on the bench, **props off**, battery only, FC on Betaflight
2026.6.2 (`diff_all_2026-12-16_171659.txt`, mask 111), PC Wi-Fi power save off. `pc_hold.py` streamed SETPOINT at 50 Hz after `a`
(ARM_CONTROL_REQUEST) and never sent `t`. ESP firmware: this branch with
the diagnostic env named below, flashed over OTA.

| Run | Files | ESP env | Channel | FC | Length after `a` |
|---|---|---|---|---|---|
| 1 | `uplink_late_2026-12-17_130537.*`, `pc_hold_2026-12-17_130538.*` | `esp_late_log_ota` | 6 | armed, SD at PC (see note 1) | 300 s |
| 2 | `uplink_loop_parado_2026-12-17_133148.csv`, `pc_hold_2026-12-17_133244.*` | `esp_loop_timing_ota` | 6 | disarmed, SD at PC, motors stopped | 300 s |
| 3 | `uplink_loop_ralenti_2026-12-17_133922.csv`, `pc_hold_2026-12-17_134003.*` | `esp_loop_timing_ota` | 6 | armed, SD at pilot, throttle stick low, motors at idle | 300 s (LINK_FAILSAFE at 38 s) |
| 4 | `uplink_late_parado_2026-12-17_135246.*`, `pc_hold_2026-12-17_135254.*` | `esp_late_log_ota` + `SEAME_AP_CHANNEL=1` | 1 | disarmed, SD at PC, motors stopped | 300 s |

Recorded with `late_log.py listen` / `rt_profile.py listen` (UDP 5770) next to
`pc_hold.py`. The ESP accepts ARM_CONTROL with the FC disarmed (`link.cpp`
`handle_arm`), so runs 2 and 4 stream the same SETPOINTs with the motors stopped.

Note 1: in run 1 a FC_TELEMETRY gap at 62.9 s made `pc_hold.py` go from idle to
LANDED (land stick 1130 + HOLD, its rule for telemetry that is not fresh). With
props off the PID I-term then wound up (throttle above `min_check`, `core.c`
L860-866) and motors 2-4 ran at 1870-1960 µs.

## Results

**ESP loop (runs 2 and 3).** `loop()` period over 4.8 M and 5.3 M loops: median 60 /
54 µs, p99 216 / 192 µs, **max 7.3 / 6.8 ms**. The Wi-Fi SDK runs between loops, so
neither the gateway code nor the SDK held the CPU near 150 ms. 8 and 11 of the
1 s reports were lost on the way; the 146 STALE of run 2 cannot all fall in those.

**Motors (runs 2 and 3).** SETPOINT_STALE per second of streaming: 0.49 stopped
(146 in 300 s), 0.45 at idle (17 in 38 s, before the LINK_FAILSAFE). No measurable
difference.

**PC sending (runs 1 and 4).** `t_send_us` of consecutive seqs: every 20 ms, max 49
ms (run 1) and 44 ms (run 4). The PC is not late.

**SETPOINT arrival at the ESP (runs 1 and 4).** Arrival gaps from `micros`. A gap
with exactly 20 (or 40) seqs missing is a late-log record packet lost on its way
back to the PC (one batch = 20 records), not a SETPOINT gap. Those are left out:

| | Run 1, channel 6 | Run 4, channel 1 |
|---|---|---|
| Gaps > 150 ms, per 5 min | 160 | 124 |
| Gaps > 250 ms | 6 | **0** |
| Largest gap | 554 ms | **203 ms** |
| Gaps > 150 ms with no SETPOINT lost | 199 of 201 | 130 of 130 |
| `late_log.py analyze` lateness: median / p99 / max | 11 / 210 / 601 ms | 5 / 138 / 195 ms |
| Refused as late by the ESP | 216 | **0** |
| LINK_FAILSAFE | 1 | **0** |

After a gap the held SETPOINTs arrive together (median 6 within 20 ms). Almost
none is lost: they are held up between the PC and the ESP, and the ESP reads
them as soon as they arrive (loop data above).

## Open

- Where the SETPOINTs wait (the PC's Wi-Fi card and driver, or retries in the air)
  is not measured. Channel 6 has six strong neighbour networks; channel 1 fewer.
- On channel 1, gaps of 150-203 ms remain, about 2 every 5 s. Between T_fresh
  (150 ms) and T_loss (250 ms) the ESP sends the hold output with HOLD and
  **neutral (throttle 1000)** without HOLD (`link.cpp` L252-271).
- Runs 1 and 4 differ in arming too (armed / disarmed); runs 2-3 showed arming
  does not change the STALE rate. More runs per condition are planned.
