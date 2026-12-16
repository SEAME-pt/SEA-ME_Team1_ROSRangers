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

## 2026-12-09 · `diff_all_2026-12-09_142221.txt`

| Setting | Before | After | Why |
|---|---|---|---|
| `alt_hold_deadband` | 20 (default) | **40** | With `ap_hover_throttle = 1300` the ALTHOLD rest band, in throttle-command units after the throttle curve (`thr_hover = 30`, `thr_expo = 80`), goes from 1240–1440 to 1180–1580: about 1345–1710 µs → 1245–1805 µs of stick. The stick centre (1500 µs → command ≈ 1297) holds the height with both values; the earlier "about 0.32 m/s" left the curve out. Outside the band the rate rises linearly to 3 m/s (`alt_hold_climb_rate = 30` is in dm/s, `alt_hold_multirotor.c` L77). Calculated from the 2026.6.2 source, not measured. Approved by BrunoBMFT on #236 (2026-12-03); ADR-010 update 2026-12-09. To check in the first cage flight (#239) |

Set on the FC on 2026-12-09 at 14:21, props off, battery in: `fc_cli.py --write run "set alt_hold_deadband = 40" --save`, then `fc_cli.py dump`. The before-file `diff_all_2026-12-09_142152_before.txt` is identical to `diff_all_2026-12-04_115330.txt`, and the new `diff_all_2026-12-09_142221.txt` differs from it only by `set alt_hold_deadband = 40`. CLI read: `cli_read_2026-12-09_142216.txt`.

Radio (RadioMaster Pocket, model MODEL06), same day, props off (#236, the safety pilot's condition): SD's type in SYS → HARDWARE changed from Toggle to **2POS**, and the start-up switch warning for SD turned on (model setup → Preflight Checks → S-Warning: D, stored at the pilot position, LED on). Powering the radio on with SD at ground control (LED off) shows "Switch warning SD↓" until SD goes to LED on; with LED on there is no warning. SA's type was left unchanged. `MSP_RC` over USB afterwards: LED on = AUX4 2000 µs (MSP Override off), LED off = AUX4 1000 µs (on), AUX1 (SA) 1000 µs, the same as before the change.

## 2026-12-10 · mask 111 bench test (#236), then back to mask 8: `diff_all_2026-12-10_155826.txt`

| Time | File | Change |
|---|---|---|
| 11:48 | `diff_all_2026-12-10_114843_before.txt` | Identical to `diff_all_2026-12-09_142221.txt` |
| 11:49 | `diff_all_2026-12-10_114904.txt` | `msp_override_channels_mask` 8 → **111** (PC take-off bench test, props off, #236). The ESP ran sd-gw 0.3.0 for the test |
| 15:57 | `diff_all_2026-12-10_155753_before.txt` | Also differs from 11:49 by `set acc_trim_roll = -2` (added) and `vtx_channel = 1` / `vtx_freq = 5865` (no longer in the diff, so back to their defaults). These were not made with `fc_cli.py`, and who made them, and how, was not recorded |
| 15:58 | `diff_all_2026-12-10_155826.txt` | `msp_override_channels_mask` 111 → **8**. The ESP went back to the `dev` firmware the same minute |

## 2026-12-14 · `diff_all_2026-12-14_162437.txt`

| Setting | Before | After | Why |
|---|---|---|---|
| `altitude_source` | `RANGEFINDER_PREFER` | **`RANGEFINDER_ONLY`** | The barometer drifts (+123 cm in 5 min at rest, #200; −2 to 83 cm on the bench on 2026-12-14). `RANGEFINDER_PREFER` still fuses it into the height that ALTHOLD uses (`position_estimator.c` L430–L446: baro R 1500 cm², rangefinder R 25 cm²). With `RANGEFINDER_ONLY` the baro is skipped (L430–L431) |

Set on the FC on 2026-12-14 at 16:24, props off, battery in: `fc_cli.py --write run "set altitude_source = RANGEFINDER_ONLY" --save`, then `fc_cli.py dump`. The before-file `diff_all_2026-12-14_162408_before.txt` is identical to `diff_all_2026-12-10_155826.txt`, and the new file differs from it only by `set altitude_source = RANGEFINDER_ONLY`. CLI read: `cli_read_2026-12-14_162432.txt`.

Known limit, from the 2026.6.2 source: the estimator drops every rangefinder reading below 10 cm (`RANGEFINDER_MIN_ALT_CM`, `position_estimator.c` L96 and L106). With the baro skipped, the FC height is invalid 2 s after the last reading above 10 cm (L94, L639–L640), and ALTHOLD switches off while it is invalid (`core.c` L1166–L1185).

## 2026-12-14 · Custom firmware `seame_min1` (rangefinder minimum 10 → 1 cm): `diff_all_2026-12-14_184001.txt` (current)

The FC runs a local build of Betaflight 2026.6.2 with one source line changed. The configuration is unchanged: the settings in `diff_all_2026-12-14_184001.txt` are identical to `diff_all_2026-12-14_182824.txt` (`fc_cli.py compare-diffs`); only the version header line differs.

| Item | Value |
|---|---|
| Source | Betaflight `e0b7bb01b` (the 2026.6.2 release), target config `ODDITYRCF7AIO` at config rev `3a406c5`, ARM GCC 13.3 in the Betaflight `tools/` folder |
| Change | `src/main/flight/position_estimator.c` L96: `#define RANGEFINDER_MIN_ALT_CM 10` → `1`. Nothing else |
| Build options | The same 14 as the cloud build `d093b8fa48a8292d13ad3552d950be36` that was on the FC: `CLOUD_BUILD USE_ALTITUDE_HOLD USE_DSHOT USE_OPTICALFLOW USE_OSD USE_OSD_SD USE_PINIO USE_POSITION_HOLD USE_RANGEFINDER USE_SERIALRX USE_SERIALRX_CRSF USE_TELEMETRY USE_TELEMETRY_CRSF USE_VTX` |
| Reproducibility | The unchanged source built the same way differs from the official cloud hex (SHA-256 `81f5d6e157857d198d7b4be1f79d19153001da0465eabf5cee43eab7df1a9863`) only by 22 bytes, the build date and time strings |
| Hex | `betaflight_2026.6.2_ODDITYRCF7AIO_seame_min1.hex`, 1 060 777 bytes, SHA-256 `d7c9c990955afa7721df2a213ff7b9aa8d9eb54459e31d8bd24dcccdc457d97b`. Not in Git: kept in `~/Projects/SEAME/backups/betaflight/` on the bench PC with the patch (`seame_min1.patch`) and the official cloud hex (`betaflight_2026.6.2_ODDITYRCF7AIO_cloud_d093b8fa.hex`, SHA-256 above), to be attached to PR #320 |
| How to tell it from the official build | `version` shows `Dec 14 2026 / 18:11:38 (norevision)`. `status` still shows `BUILD KEY: d093b8fa…`, because the cloud build key was passed to the build (`version.c` L33–L34), so the build key alone does not tell them apart |
| Backup before the flash | Full 512 KB flash read twice over DFU, identical: `~/Projects/SEAME/backups/betaflight/betaflight_2026.6.2_flash_2026-12-14.bin`, SHA-256 `f2d900fe8a98fff74bdeb417055497c2ddf205facbfbbeb5fdc7c3663e2806e6`. Its program areas are byte-identical to the official cloud hex |
| Flash | 18:39, props off, **battery out** (see below). `dfu-util` wrote only the two program areas of the hex, `0x08000000` (480 bytes) and `0x08008000` (376 614 bytes). The configuration sector `0x08004000` (`stm32_flash_f722.ld` L29–L32) was not touched, so no settings had to be re-entered |
| Restore | Same way with `betaflight_2026.6.2_ODDITYRCF7AIO_cloud_d093b8fa.hex` (same two areas), battery out |

**Why.** With the official firmware the estimator drops every MTF-02P reading below 10 cm (L96, L106). Bench, 2026-12-14, props off, drone held level over the floor, MSP 58 (MTF only):

| Real height | 0 | 2 | 5 | 8 | 10 | 15 | 20 cm |
|---|---|---|---|---|---|---|---|
| MTF-02P | 1 | 1 | 2 | 2 | 4–5 | 10 | 14 cm |

In `results/sensor_dash_2026-12-14_175324.csv` (10 Hz rows of the latest MSP 58 value; `results/` is not in Git) no row shows 0 or out of range while the drone stood on the floor; it read 1 cm. 685 rows between t 695 and 1006 s have an empty `range_cm` (MSP 58 gave a negative value, no reading); all of them are while the drone was held by hand for the 5–20 cm steps. Effects with the official firmware, same file:

- Below about 15 cm real the FC height had no measurement and drifted (to −52 m in 6 min).
- The height zero is the first accepted reading since power-up or since arming (L472–L474; cleared at init L258 and on arming L718–L719), not the floor. In that run, with the drone held still at 15 cm and 20 cm (MTF 10 and 14 cm), the FC read −12 and −8 cm.

With `seame_min1` (`results/sensor_dash_2026-12-14_184328.csv`): on the ground MTF 1, FC −1 to 0 cm, steady; 10 cm real: MTF 4, FC 2; 15 cm: MTF 10, FC 8; 20 cm: MTF 14, FC 12. The FC height followed the MTF the whole time and did not drift. The zero is the floor. Optical flow is not affected: the MTF driver marks flow out of range below 80 mm (`rangefinder_lidarmt.c` L43, L170, L188).

**DFU needs the battery out.** With the battery in, `bl` left the FC unable to enumerate (kernel: `device descriptor read/64, error -110` four times, then `unable to enumerate USB device`; recovery only by removing battery and USB). The MTF-02P on UART1 streams into PA10 (`config.h` L55), which is the STM32F72x ROM bootloader's USART1 RX (ST AN2606 Rev 71, Table 98, Figure 58: the bootloader locks onto the first interface with activity). With the battery out the DFU device (`0483:df11`) enumerated in under 1 s on the same cable and port.

**Heading drift after power-up.** After the 18:46 power-up the heading drifted 0.57°/s with the drone still; `MSP_RAW_IMU` gyro Z read 9 LSB (× 0.061°/s = 0.55°/s, `gyro_init.c` L817, `accgyro.h` L41). A reboot with `fc_cli.py reboot` at about 18:56, drone still, gave 0° in 30 s. Why the 18:46 calibration kept an offset is not known.
