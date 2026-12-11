# Betaflight 2026.6.2 configuration changes

Each change to the flight controller gets an entry here, and a new `diff all` file when it is a checkpoint.
To restore a version, flash the firmware below and paste its `diff all` file in the Betaflight CLI (it ends with `save`).
A 4.5.1 `diff all` cannot be pasted into 2026.6.2 (ADR-014).

## 2026-10-28 · Firmware flash

| Item | Value |
|---|---|
| Firmware | Betaflight 2026.6.2 (`e0b7bb01b`), MSP API 1.48, target `ODDITYRCF7AIO` (STM32F722) |
| Build | Cloud build from app.betaflight.com, 2026-10-28 19:14. Options: CRSF, OSD (analog), DSHOT, GPS, Optical Flow, Pin IO, Range Finder, VTX, **Altitude Hold**, **Position Hold** |
| Size | 408 935 bytes, so ALTHOLD fits the 512 KB F722 |
| Hex | `betaflight_2026.6.2_STM32F722_ODDITYRCF7AIO_d5751476.hex`, SHA-256 `0ed4c9789e24d73d603e13c85327f412911cdd150b604ab193fab49bf46fe6ea`. Not in Git: attached as `betaflight_2026.6.2_ODDITYRCF7AIO_hex.zip` to PR #133 |
| Flash | Full chip erase. On Ubuntu, Chrome needs a udev rule for the DFU device (`0483:df11`) |

## 2026-10-28 · `diff_all_2026-10-28.txt` (configuration re-entered by hand)

Re-entered from `../4.5.1/diff_all_2026-10-28_before_upgrade.txt`. Differences from 4.5.1:

| Setting | 4.5.1 | 2026.6.2 | Why |
|---|---|---|---|
| `align_board_roll` | (default) | **180** | After the flash the Setup tab showed roll 179° with the board flat. 2026.6.2 handles this target's gyro orientation differently. Checked: nose down, roll right and yaw right all match. `align_board_yaw = -45` unchanged. |
| `d_min_roll/pitch` → `d_roll/pitch` | 44 / 49 | 44 / 49 | Renamed in 2026.6. The old `d_roll/pitch` (57 / 49) is now `d_max_roll/pitch`. Same tune. |
| `dshot_idle_value` → `motor_idle` | default | default (550) | Renamed. |
| `acc_calibration` | 8,0,-45 | **21,-11,-52** | Re-calibrated after the flash (`MSP_ACC_CALIBRATION`; the 2026.6.2 app has no button for it). |
| `aux` | ARM AUX1, ANGLE AUX2 high, HORIZON AUX2 middle, BEEPER, USER1 | **ARM AUX1** 1700–2100 (SA), **ANGLE AUX2** 1300–2100 (SB up or middle), **ALTHOLD AUX3** 1700–2100 (SC forward) | ALTHOLD on its own switch. HORIZON removed: SB up and middle are both ANGLE, SB down is acro (never used). BEEPER and USER1 not re-entered. |
| `angle_limit` | 60 (default) | **20** | Small flight area. |
| `beeper`, `osd_*_pos`, `osd_canvas_*`, `blackbox_disable_debug/rpm/gps` | set | default | Not re-entered. |

Left out on purpose: the beepers, the OSD element positions, `blackbox_disable_debug/rpm/gps` and the BEEPER and USER1 modes were not needed for the flight tests. Re-enter them from the 4.5.1 diff if they are needed again.

Radio (RadioMaster Pocket, model MODEL06): CH5 = SA, CH6 = SB (its source was `MAX`, so SB did nothing and ANGLE was always on; fixed), CH7 = SC (new).

Bench check on 2026-10-28, LiPo connected, **props off**: SA arms (idle about 1060, no runaway), SC reaches AUX3, switching the radio off stops the motors in about 1 s (failsafe DROP), and the drone does not re-arm until SA is reset. ALTHOLD does not show on the bench: 2026.6.2 only engages it once the throttle has been raised.

## 2026-10-28 to 2026-10-29 · Throttle and ALTHOLD tuning (no `diff all` per step)

| Date | Change | Why |
|---|---|---|
| 2026-10-28 | `throttle_limit_type = SCALE`, `throttle_limit_percent = 75`, `thr_mid = 50`, `thr_hover = 45`, `thr_expo = 50` | Soften the throttle. In 2026.6.2 `thr_mid` is the stick position of the hover point and `thr_hover` the output there. |
| 2026-10-29 | `throttle_limit_percent` 75 → **60**, `thr_expo` 50 → **80**, `angle_limit` 20 → **15**, `alt_hold_climb_rate` 50 → **30** | In the first flights a small stick move climbed far too fast for a small indoor area. |
| 2026-10-29 | `altitude_lpf` 300 → **100** | Blackbox: the baro reading jumps by metres within half a second when the props blow on it. |
| 2026-10-29 | `thr_hover` 45 → **30**, `ap_hover_throttle` 1275 → **1300** | Blackbox: the drone hovers at throttle command ~1300 (motors ~21 %). Stick centre is now hover, which is also ALTHOLD's hold band. |

### Blackbox findings, 2026-10-29

Logs not in Git: `BTFL_BLACKBOX_LOG_PILOTIX-BROOK_20261029_122340` and `_144308`, attached as `blackbox_2026-10-29.zip` to GitHub #134.

- **Hover:** throttle command ~1300, motors ~21 %, attitude within ±1° with the sticks centred.
- **ALTHOLD worked once:** engaged after ~15 s of steady hover, it held for ~45 s with steady motors (log 15).
- **ALTHOLD failed twice:** engaged during the climb, right after the baro reading jumped from about −5 m to +5.5 m, the drone kept climbing and hit something (logs 16 and 17). The DPS310 sits uncovered under the props. The usual fix is open-cell, non-conductive foam over it; not done.
- **Drift:** level on the bench (pitch 0.1°, roll −0.1°) and level in flight, yet it drifts slowly. Without a position sensor that is expected.
- **#131:** stable hover with no stick input until a physical contact drove one motor to 0 % and the others to ~91 %.

## 2026-10-30 · `diff_all_2026-10-30.txt`

Configuration after the changes above. Same as `diff_all_2026-10-28.txt` plus `alt_hold_climb_rate`, `altitude_lpf`, `ap_hover_throttle`, `angle_limit = 15` and the rateprofile 0 throttle settings.

## 2026-11-25 · New FC (#189, incident #184)

| Item | Value |
|---|---|
| FC | New ODDITYRCF7AIO (STM32F722), USB serial `386236743135`, `mcu_id 002f003e3135511038333636`. Replaced by Thiago on 2026-11-25; the old FC is retired (its USB data path was damaged, #184) |
| Firmware | Betaflight 2026.6.2 cloud build (`e0b7bb01b`), build key `d093b8fa48a8292d13ad3552d950be36` (from `status`): CRSF, OSD (analog), DSHOT, Pin IO, VTX, Optical Flow, Range Finder, Altitude Hold, Position Hold. No GPS, no Flight Plan. **Not** the 2026-10-28 hex above, which has GPS: do not flash that one to this FC. The no-GPS hex is not attached yet |
| Settings | The `diff_all_2026-10-30.txt` baseline, without the old FC's `acc_calibration` (`21,-11,-52,1`), plus the MTF-02P setup below. The new board was first calibrated on 2026-11-25 (`43,27,-26,1`), before it was fully assembled. Captured read-only in `diff_all_2026-11-25_112415.txt` |

Lines added on top of the baseline (Thiago, #189 comment of 2026-11-27):

| Setting | Why |
|---|---|
| `serial UART1 1 115200 57600 0 115200` | MTF-02P on UART1, MSP 115200 (ADR-011, ADR-016 update 2026-11-24) |
| `rangefinder_hardware = MTF02P`, `opticalflow_hardware = MT` | The MTF-02P's ToF height and optical flow |
| `altitude_source = RANGEFINDER_PREFER` | ALTHOLD prefers the rangefinder over the baro (ADR-016) |
| `poshold_position_source = OPTICALFLOW_ONLY` | Position Hold from the flow, no GPS (ADR-016 update 2026-11-24) |
| `aux 3 11 2 1700 2100 0 0` | POS HOLD on AUX3 1700–2100, the same SC range as ALTHOLD |
| `ap_max_angle = 15` | The most the autopilot may tilt in ALTHOLD/POSHOLD, the same as `angle_limit = 15` (default 50) |

## 2026-11-27 · `diff_all_2026-11-27_145012.txt`

| Setting | Before | After | Why |
|---|---|---|---|
| `acc_calibration` | 43,27,-26,1 | **1,0,-46,1** | Re-calibrated on the new FC (#189) by Paulo with the drone fully assembled, props off, flat and still (`MSP_ACC_CALIBRATION` over USB; the 2026.6.2 app has no button for it). |

Motor pole count checked the same day (#189, Open Questions "Physical checks"): one motor bell has 12 magnets, so `motor_poles = 12` is right and stays (no change).

Nothing else changed: the rest of the file is the same as `diff_all_2026-11-25_112415.txt`. Read-only capture: `cli_read_2026-11-27_145007.txt`.

## 2026-12-02 to 2026-12-03 · `diff_all_2026-12-03_175812.txt`

| Date | Setting | Before | After | Why |
|---|---|---|---|---|
| 2026-12-02 | `aux 4 50 3 900 1300 0 0` | (none) | **MSP OVERRIDE on AUX4 900–1300** | SD, 2 positions: LED on = pilot, LED off = ground (#236). Used in the #257 bench tests, props off |
| 2026-12-02 | `msp_override_channels_mask` | 0 | **8** | The ground overrides yaw only on the bench (#236, #257) |
| 2026-12-03 | `feature RANGEFINDER`, `feature OPTICALFLOW` | off | **on** | Without them Betaflight never runs the RANGEFINDER and OPTICALFLOW tasks (`tasks` listed neither), so `MSP_SONAR_ALTITUDE` stayed at −1 although the MTF-02P was sending valid frames (#108) |
| 2026-12-03 | `opticalflow_rotation` | 0 | **270** | Flow axes were swapped and inverted, see below (#108) |
| 2026-12-03 | `opticalflow_flip_x` | OFF | **ON** | Same |

The features were off since the new FC (2026-11-25): `rangefinder_hardware` and `opticalflow_hardware` alone only detect the sensor.

### MTF-02P bench checks, 2026-12-03, props off

- **Raw frames** (`serialpassthrough UART1 115200`, about 48 Hz): the distance reads 20 mm resting and up to about 1000 mm lifted, so the sensor was fine. The frames carry MSPv2 0x1F01 (distance) and 0x1F02 (flow).
- **Sensor jumper:** both protocol jumpers on the back of the MTF-02P (PX4 and ArduPilot, silkscreen "INAV") are bridged. Without them Betaflight receives nothing (#108 comment of 2026-11-25). Betaflight 2026.12 adds Micolink for this sensor, so check the jumpers and `serial UART1` after a firmware update.
- **Height** (`MSP_SONAR_ALTITUDE` over USB, drone held level, 5 s per height, 50 of 50 readings valid, spread ±0.5 cm):

  | Real (cm) | Carpet (2 runs) | Black tatami (2 runs) | White table (1 run) |
  |---|---|---|---|
  | 20 | 15.7, 16.0 | 17.0, 17.2 | 12.0 |
  | 30 | 26.9, 27.0 | 27.7, 29.0 | 23.6 |
  | 50 | 47.0, 47.6 | 49.0, 48.0 | 44.9 |
  | 100 | 97.7, 98.0 | 99.3, 99.1 | 96.1 |

  The heights were measured by hand to the sensor, so part of the steady 1–4 cm offset may be the ruler.
- **Flow quality** over the carpet: 102–117 at about 50 cm (Betaflight needs `poshold_opticalflow_quality_min = 30`).
- **Flow orientation.** Betaflight's position estimator expects x = right and y = forward (`position_estimator.c`). With rotation 0 and flip OFF, the raw flow gave x negative moving forward and y negative moving right, so the estimator would have read forward as left and right as backward. Position hold would have pushed the wrong way. With rotation 270 and flip_x ON, the processed flow (`debug_mode = OPTICALFLOW`, values 6 and 7) read forward y +96, backward y −159, right x +359, left x −239 (sums over each move).
- **Not checked yet:** that the gyro compensation removes tilt in place (the flow should stay near 0 when the drone only tilts). Check it in the first flight in the cage (#239) or with `debug_mode = OPTICALFLOW` again.
- `debug_mode` is back to `NONE`. With it on and `MSP_DEBUG` polled at about 100 Hz over USB, the FC's USB stopped answering (write timeout) until a power cycle. At 10 Hz with it off, 2 minutes ran without a failure. Poll the FC gently.

Read-only capture: `cli_read_2026-12-03_175806.txt`.

## 2026-12-04 · `diff_all_2026-12-04_101445.txt` = `diff_all_2026-12-04_115330.txt` (set 2026-12-04 11:53; the two files are identical)

| Setting | Before | After | Why |
|---|---|---|---|
| `serial_update_rate_hz` | 100 (default) | **500** | Betaflight answers MSP once per SERIAL task pass. At 100 Hz the ESP's RC at 50 Hz took almost every slot and the status and attitude polls starved (#252). ADR-009 entry 2026-11-30, approved by BrunoBMFT on #252 on conditions. |

Set on the FC on 2026-12-04 at 11:53, after #278 merged (Bruno's condition): `fc_cli.py --write run --save "set serial_update_rate_hz = 500"`, then `fc_cli.py dump`. The new `diff_all_2026-12-04_115330.txt` is identical to `diff_all_2026-12-04_101445.txt`, and the before-file `diff_all_2026-12-04_115256_before.txt` is identical to `diff_all_2026-12-04_102207.txt` (100 Hz), so the only change is that one line. `tasks` in `cli_read_2026-12-04_115324.txt` (USB only, no battery): SERIAL 498 Hz, CPU 51 %, GYRO / FILTER / PID 0 late, the same as the USB-only baseline.

Bench test on 2026-11-27 (props off, set to 500 and back to 100 the same day): CPU 51 % and GYRO/PID 7968 Hz with 0 late at both rates (no ESP traffic); while streaming, attitude age at most 33 ms (was 3.2 s), status at most 186 ms, 87 requests a second, RC 50 a second with none replaced. Log: `link_logs/drone_252_fc500_2026-11-27.log`. Captures: `diff_all_2026-11-27_151050_before.txt`, `diff_all_2026-11-27_151201.txt` (500), `diff_all_2026-11-27_151446_before.txt`, `cli_read_2026-11-27_151155.txt`.

Load while the ESP streams (Bruno's condition, 2026-12-04, battery in, props off, FC disarmed, safety pilot present), both rates in the same conditions a few minutes apart:

| | 100 Hz | 500 Hz |
|---|---|---|
| CPU / cycle time | 63 % / 126 µs | 65 % / 126 µs |
| GYRO / FILTER / PID | 7968 Hz, 0 late | 7968 Hz, 0 late |
| PID average time | 52 µs | 51 µs |
| ACC / ATTITUDE late (of runs) | 378 / 211 (about 0.1 %) | 349 / 196 (about 0.1 %) |
| SERIAL rate, average time, average load | 53 Hz, 60 µs, 0.3 % | 431 Hz, 16 µs, 0.7 % |
| Capture | `cli_read_2026-12-04_102201.txt` | `cli_read_2026-12-04_101439.txt` |

Two load baselines, compare only like with like (ADR-009, agreed by BrunoBMFT on #252, 2026-12-04): **51 % / 0 late** with USB only (no battery, receiver off; 2026-11-25, 2026-11-27) and **63 % / 0 late** with the battery in, receiver on and the ESP streaming (2026-12-04). The step from 51 % to about 64 % comes from the battery: with it in, the receiver runs (RX 250 Hz instead of 0) and PID takes 52 µs instead of 39 µs, at 100 Hz as well. 500 Hz itself adds about 2 points and no `late` on GYRO, FILTER or PID. While streaming at 100 Hz the SERIAL task got only 53 passes a second.

Link while streaming, same session (`link_logs/a252_2026-12-04.log`, `link_logs/a252_100hz_2026-12-04.log`; `ground_link.py` output, FC_HEALTH every 0.5 s). Each log has one ~1.1 s FC dropout (`FC_LINK_LOST` → `FC_LINK_RESTORED`, `vbat` restarting from 0.65 V): the FC rebooting when `fc_cli.py dump` leaves the CLI after the `tasks` capture (`diff all` written at 10:14:45 and 10:22:07, the link lost about 1 s later), as planned. The figures below are with the FC up; during the dropout status reaches 1088 ms (500 Hz) and 1119 ms (100 Hz). At 500 Hz status age at most 109 ms, attitude at most 52 ms, 87 requests a second, RC 50 a second with none replaced, and `override` ON / OFF following SD (#236, mask 8); at 100 Hz status up to 322 ms, attitude up to 3.4 s, RC 45 a second with 189 replaced in 40 s, `override` OFF (SD not flipped in that run). The FC was set back to 100 and saved at 10:15: `diff_all_2026-12-04_102207.txt` is the same as `diff_all_2026-12-03_175812.txt`. Before-files: `diff_all_2026-12-04_100925_before.txt`, `diff_all_2026-12-04_101542_before.txt`.

## 2026-12-09 · `diff_all_2026-12-09_142221.txt` (current)

| Setting | Before | After | Why |
|---|---|---|---|
| `alt_hold_deadband` | 20 (default) | **40** | With `ap_hover_throttle = 1300` the ALTHOLD rest band, in throttle-command units after the throttle curve (`thr_hover = 30`, `thr_expo = 80`), goes from 1240–1440 to 1180–1580: about 1345–1710 µs → 1245–1805 µs of stick. The stick centre (1500 µs → command ≈ 1297) holds the height with both values; the earlier "about 0.32 m/s" left the curve out. Outside the band the rate rises linearly to 3 m/s (`alt_hold_climb_rate = 30` is in dm/s, `alt_hold_multirotor.c` L77). Calculated from the 2026.6.2 source, not measured. Approved by BrunoBMFT on #236 (2026-12-03); ADR-010 update 2026-12-09. To check in the first cage flight (#239) |

Set on the FC on 2026-12-09 at 14:21, props off, battery in: `fc_cli.py --write run "set alt_hold_deadband = 40" --save`, then `fc_cli.py dump`. The before-file `diff_all_2026-12-09_142152_before.txt` is identical to `diff_all_2026-12-04_115330.txt`, and the new `diff_all_2026-12-09_142221.txt` differs from it only by `set alt_hold_deadband = 40`. CLI read: `cli_read_2026-12-09_142216.txt`.

Radio (RadioMaster Pocket, model MODEL06), same day, props off (#236, the safety pilot's condition): SD's type in SYS → HARDWARE changed from Toggle to **2POS**, and the start-up switch warning for SD turned on (model setup → Preflight Checks → S-Warning: D, stored at the pilot position, LED on). Powering the radio on with SD at ground control (LED off) shows "Switch warning SD↓" until SD goes to LED on; with LED on there is no warning. SA's type was left unchanged. `MSP_RC` over USB afterwards: LED on = AUX4 2000 µs (MSP Override off), LED off = AUX4 1000 µs (on), AUX1 (SA) 1000 µs, the same as before the change.
