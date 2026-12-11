---
title: MTF-02P Bench Results
type: report
status: draft
date: 2026-12-09
updated: 2026-12-09
project: SEA autonomous drone
tags:
  - hardware
  - sensors
  - props-off
---

# MTF-02P Bench Results

> [!info] Bench only, props off (#200). Before Betaflight uses the MTF-02P for ALTHOLD and Position Hold in the cage (#240, REQ-NAV-002), this note measures how good its height and flow are, next to the baro. It is the basis for the REQ-SEN-001 draft ([[Requirements]]).

## 1. Set-up

- **Drone:** the 2.5" drone, Betaflight 2026.6.2 with `diff_all_2026-12-09_142221.txt` (`drone/config/betaflight/2026.6.2/`, committed with #292 / #236; it differs from `diff_all_2026-12-04_115330.txt` only by `alt_hold_deadband = 40`, which does not touch these sensors). The MTF-02P is on UART1 with `feature RANGEFINDER`, `feature OPTICALFLOW`, `opticalflow_rotation = 270` and `opticalflow_flip_x = ON` (#108, [[ADR-016 Flow Sensor Path|ADR-016]] update 2026-12-03).
- **Conditions:** 2026-12-09, props off, FC disarmed (SA off), battery and USB-C in ([[Safety Rules]] #16), indoors, lab floor. Two people: one holds the drone, one runs the laptop.
- **Height and baro:** read over the FC's USB with MSP: the baro log at 5 Hz, the height log at about 17 Hz. `MSP_SONAR_ALTITUDE` (58) is the MTF-02P rangefinder, and `MSP_ALTITUDE` (109) is the FC's altitude estimate, labelled "baro" below.
- **Flow:** raw MTF-02P frames through `serialpassthrough UART1 115200`, about 48 Hz. MSPv2 `0x1F02` is the flow and `0x1F01` the distance. These are the sensor's own values, before Betaflight's rotation, flip and gyro compensation. In the raw frame, the drone moving forward shows as negative x.
- **Logs:** in `mtf02p_bench/` next to this note. Tables and plots come from `drone/tools/mtf02p/mtf02p_analyze.py`, tested by `drone/tests/tools/test_mtf02p.py`:

```bash
python3 drone/tools/mtf02p/mtf02p_analyze.py \
  --height "docs/PraticalPlan/05 Hardware/mtf02p_bench/height_2026-12-09_162523.csv" \
  --baro "docs/PraticalPlan/05 Hardware/mtf02p_bench/baro_rest_2026-12-09_161632.csv" \
  --flow "docs/PraticalPlan/05 Hardware/mtf02p_bench/flow_2026-12-09_163639.csv" \
  --plots "docs/PraticalPlan/05 Hardware/mtf02p_bench"
```

## 2. Height against the tape

The drone was held level and still by hand, with the sensor at each height above the floor (tape measure, about ±1 cm). Each height ran for 5 s, about 85 readings, with 0 missing.

| Real (cm) | Rangefinder mean (cm) | Error (cm) | ± (cm) | Baro (cm) |
|---|---|---|---|---|
| 20 | 14.0 | −6.0 | 0.0 | −56 |
| 50 | 48.3 | −1.7 | 0.5 | −22 |
| 100 | 100.0 | 0.0 | 0.0 | +30 |
| 150 | 150.9 | +0.9 | 0.3 | +81 |

![[mtf02p_bench/height.png]]

- From 0.5 m to 1.5 m the rangefinder is within **2 cm** of the tape, with a spread under 1 cm. At 20 cm it reads 6 cm low. Position hold flies at about 1 m (REQ-NAV-002), so this does not matter there, but it does for take-off and landing.
- The 2026-12-03 runs agree (`drone/config/betaflight/2026.6.2/CHANGELOG.md`): 1–4 cm low from 20 to 100 cm on carpet and tatami, and 4–8 cm low on a white table.
- The baro follows the change in height, but its absolute value is off by more than 0.5 m and it drifts (§3).

## 3. Baro at rest

The drone rested on the floor, untouched, for 300 s (1,500 readings at 5 Hz).

| Signal | Mean (cm) | ± (cm) | Min–max (cm) | Drift, end − start (cm) |
|---|---|---|---|---|
| Baro (`MSP_ALTITUDE`) | 82.0 | 34.0 | 4–141 | **+123** |
| Rangefinder | 1.0 | 0.0 | 1–1 | 0 |

![[mtf02p_bench/baro_rest.png]]

- **With nothing moving, the baro climbed 1.2 m in 5 minutes.** The per-minute means were 28, 65, 88, 107 and 122 cm. This may be the board warming up after power-on, but that was not checked. Either way, the baro cannot hold a height on its own. It also confirms the 2026-10-29 blackbox ([[ADR-010 MSP Override|ADR-010]] update 2026-11-06).
- The rangefinder read 1 cm the whole time, so the sensor was resting below its useful range.
- Prop wash on the baro needs props on, so it waits for the cage (#239).

## 4. Flow against a 1 m floor line

The drone was carried by hand along a 1 m tape line on the floor, nose towards the end of the line, level, without rotating it. There were 3 passes at about 35 cm and 3 at about 64 cm. The heights are the rangefinder's median during each pass.

If the flow is an angular rate, its sum over a pass times the height is the distance moved. So **scale = |sum| × height ÷ 1000 mm** should be the same at every height. Example: a sum of −650 at 342 mm gives 650 × 342 ÷ 1000 = 222.

| Pass | Height (mm) | Sum x | Sum y | Scale | Cross-axis | Quality |
|---|---|---|---|---|---|---|
| 30 cm, 1 | 342 | −650 | +20 | 222 | 3 % | 104–122 |
| 30 cm, 2 | 385 | −551 | +89 | 212 | 16 % | 101–118 |
| 30 cm, 3 | 351 | −554 | −9 | 194 | 2 % | 101–112 |
| 60 cm, 1 | 649 | −265 | −9 | 172 | 3 % | 102–117 |
| 60 cm, 2 | 643 | −319 | −23 | 205 | 7 % | 91–113 |
| 60 cm, 3 | 642 | −346 | −1 | 222 | 0 % | 91–113 |

![[mtf02p_bench/flow.png]]

- **The scale holds across height.** Mean 205, range 172–222 (−16 % to +9 %). At the doubled height the sum about halves (mean 585 against 310), so the flow scales as 1 ÷ height, as an angular sensor should.
- **Repeatability:** about ±10 % from pass to pass, carried by hand. Part of this is the hand path. The tape gives the distance, not the path the sensor followed.
- **Cross-axis** stays under 7 %, except one pass at 16 %, which probably drifted sideways. Forward motion shows on one axis only.
- **Quality** stays at 91–122 throughout. Betaflight's `poshold_opticalflow_quality_min` is 30.

## 5. Not measured here

- **Gyro compensation** (the flow should stay near 0 when the drone only tilts): this needs Betaflight's processed flow (`debug_mode = OPTICALFLOW`), which froze the FC's USB when polled at about 100 Hz on 2026-12-03. It waits for the first cage flight (#239).
- **Prop wash** on the baro and on the flow: needs props on, in the cage (#239).
- **The cage floor surface:** these runs were on the lab floor. The 2026-12-03 runs showed the surface changes the height offset (a white table read 4–8 cm low). Repeat §2 on the cage floor before #240.
- **The distance Betaflight's position estimator computes** from this flow: the scale above is for the raw sensor, before Betaflight.

## 6. Related pages

- [[Height Sensor Study]] · [[ADR-016 Flow Sensor Path|ADR-016]] · [[Requirements]] (REQ-SEN-001, REQ-NAV-002) · [[Safety Rules]]

## 7. Glossary

| Term | Meaning |
|---|---|
| **MTF-02P** | MicoAir module with a ToF rangefinder and an optical-flow sensor in one, on FC UART1, sending MSPv2 ([[ADR-016 Flow Sensor Path\|ADR-016]]). |
| **Rangefinder** | A sensor that measures the distance to the floor (height). |
| **Baro** | The FC's barometer, which turns air pressure into height. Here it means the FC's altitude estimate read with `MSP_ALTITUDE`. |
| **Optical flow** | How fast the floor texture moves under the camera, as an angular rate. Times the height, it gives the speed over the floor. |
| **Flow scale** | \|sum of the flow over a pass\| × height ÷ distance moved. For an angular sensor it is the same at every height. |
| **Cross-axis** | The flow on the axis the drone did not move along, as a share of the flow on the axis it did. |
| **Flow quality** | The sensor's confidence in each flow value, from 0 to 255. Betaflight ignores flow below `poshold_opticalflow_quality_min` (30). |
| **Serial passthrough** | A Betaflight CLI command that connects the USB straight to a UART, so the sensor's raw frames reach the laptop. The FC needs a power cycle to leave it. |
| **MSP** | MultiWii Serial Protocol, used to read values from Betaflight. |
| **FC** | Flight Controller: the OddityRC F7 AIO running Betaflight. |
| **ALTHOLD / Position Hold** | Betaflight modes that hold the height, and the position over the floor. |
| **ToF** | Time of flight: the rangefinder measures distance by timing reflected light. |
