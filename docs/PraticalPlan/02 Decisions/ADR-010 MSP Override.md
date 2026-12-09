---
title: ADR-010 — MSP Override for Setpoints
type: adr
status: accepted-with-conditions
date: 2026-10-12
updated: 2026-12-09
project: SEA autonomous drone
aliases:
  - D10
  - D10 MSP Override
tags:
  - adr
  - safety
  - msp
  - betaflight
---

# ADR-010 — MSP Override for Setpoints

> [!success] Status: ACCEPTED WITH CONDITIONS (team, 2026-10-12)
> Accepts **P2** and resolves **FC-09** in [[ESP_to_FC]]. The **FC-15** go/no-go rule stays in force: override is acceptable for autonomous use only after props-off evidence for F1–F9.

## 1. Context

| Option | Verdict |
|---|---|
| RX_MSP (the ESP is the only receiver) | ❌ Removes the ELRS kill path. The program and REQ-SAF-001 (was SAF-01), REQ-SAF-002 (was SAF-02) require the radio to always win. |
| CRSF emulation from the ESP | ❌ Same problem, more work |
| **MSP Override** | ✅ ELRS stays the primary receiver. A pilot switch hands control over and back. |

**Verified in Betaflight source** ([[Verified Facts and Sources]]):

- Present in every 4.5.1 build. `msp_override_channels_mask` (default 0) selects **raw receiver channels**. With the default `AETR1234` map: bit 0 roll, 1 pitch, 2 throttle, 3 yaw, 4+ AUX. `MSP_SET_RAW_RC` uses the same order.
- `msp_override_failsafe` defaults to **OFF** → ELRS loss still triggers the normal failsafe with override active (relevant to **FC-10**). Keep it OFF.
- **4.5.1 hazards:**
  - Switch on before the first frame → masked channels = 885 µs (full low stick).
  - The sender stops → the last values are held forever.
  - A short frame → missing masked channels = 885 µs.
- **2026.6.x** adds a 300 ms per-channel freshness guard that falls back to ELRS values ([[ADR-014 Betaflight Version|ADR-014]]).

## 2. Decision

MSP Override (mode ID 50), with these **mandatory conditions**:

1. AUX channels (ARM, modes, the override switch itself) are **never** in the mask (REQ-SAF-003 (was SAF-03), REQ-SAF-004 (was SAF-04)).
2. Every frame carries **all 8 channels**.
3. The ESP streams neutral values **before** the pilot flips the override switch. The pilot only flips it when telemetry shows `STREAMING`.
4. Staged masks: **8** (yaw) → **11** (roll+pitch+yaw, pilot on throttle) → **15** (all four, only with altitude hold or a validated altitude loop).
5. Bump-free handover: the ground initialises setpoints from the pilot's current values (`MSP_RC`).
6. On 4.5.1: **props-off bench tests only** ([[ESP_to_FC]] §11) until the upgrade.

### Update 2026-10-23: kill switch and takeover switch (team decision)

The radio has two separate safety switches. The conditions above are unchanged.

- **Kill switch:** SA, which is also the ARM switch. Releasing SA disarms and stops the motors. Tested on the bench on 2026-10-22 ([[Radio Link Tests]] RL-12, GitHub #22).
- **Takeover switch:** the MSP Override switch (the "override switch" in condition 3). Turning it off ends ground control: from that moment until it is turned on again, the drone takes commands only from the radio. Its AUX channel is not mapped yet ([[Betaflight Setup]] §1). It stays out of the mask (condition 1).

### Update 2026-11-24: the takeover switch is SD, held (team decision, confirmed by the safety pilot)

> [!note] Replaced by the update of 2026-12-09 below: SD is a 2-position switch, LED on = pilot, LED off = ground control. "Held / released" no longer applies.

- **Decided:** the takeover switch is **SD** on the RadioMaster Pocket, held. **Released = MSP Override off, radio only** (REQ-SAF-002, the 2026-10-23 definition). **Held = ground control may run.** Confirmed by the safety pilot (BrunoBMFT) on PR #235, 2026-11-24. This replaces what was said on 2026-11-23: a latching 2-position switch on AUX4 (CH8).
- **Proposed, pending a dated ADR-010 entry (GitHub #236):** while SD is held, moving the throttle stick does not change the drone's throttle; on release, the stick's position becomes the reference and the pilot raises or lowers the throttle from there, so the throttle does not jump at the handover. No approved stage covers this yet. **Until it is accepted, masks 8 and 11 apply and the throttle stays with the pilot** (the throttle-only stage of 2026-11-06 is still on hold).
- **To map and test props-off before any override flight** (#236; REQ-SAF-002, REQ-SAF-004, REQ-SAF-005, [[Safety Rules]] #14):
  - the AUX channel SD sends and the Betaflight mode range it drives (saved in `diff all`);
  - that SD released always ends ground control;
  - that takeover still works when the ESP misbehaves.
- SD stays out of the override mask (condition 1).

### Update 2026-11-06: throttle-only stage proposed, on hold

On 2026-10-30 the team proposed a first stage before 8 → 11 → 15: **mask 4 (throttle only) with ALTHOLD on**. With ALTHOLD, the throttle channel becomes a vertical-speed command (centre holds the height), so the ground could do "take off, hold a height, land" while the pilot keeps roll, pitch and yaw.

It is **on hold**, because it assumes the drone already holds its height, and it does not:

- The blackbox of 2026-10-29 shows the DPS310 barometer, uncovered under the props, jumping when the props blow on it; ALTHOLD engaged during a climb kept climbing twice; the drone drifts sideways with no position sensor ([[ADR-014 Betaflight Version|ADR-014]], GitHub #134 "Known limits").
- A height limit "enforced in the ground program" cannot work while the only height reading is the same barometer.

Conditions 1–6 above are unchanged, and [[Safety Rules]] #14 stays bench-only. The stage can be proposed again when both hold:

1. Stable hover and ALTHOLD within ±30 cm in the flight area (GitHub #134).
2. A reliable height source. The proposal is a ToF height and optical-flow sensor that Betaflight 2026.6.2 already supports ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-06, [[Height Sensor Study]]).

### Update 2026-12-09: SD is a 2-position switch (LED on = pilot), the throttle stage and the ALTHOLD deadband (team 2026-12-02, safety pilot BrunoBMFT on #236, 2026-12-03)

This replaces "held / released" of the 2026-11-24 update. Conditions 1–6 are unchanged.

- **SD positions:** SD stays where it is put, like SA. **LED on = pilot**: MSP Override off, radio only (REQ-SAF-002). **LED off = ground control may run.** Pre-flight order: SD to the pilot position (LED on), then arm with SA ([[Safety Rules]] #7).
- **Set up on 2026-12-02, props off:** SD on CH8 (AUX4), MSP OVERRIDE (mode 50) on AUX4 at 900–1300 µs (`aux 4 50 3 900 1300 0 0`), `msp_override_channels_mask = 8` (yaw only, stage 1). In `diff_all_2026-12-03_175812.txt` (`drone/config/betaflight/2026.6.2/CHANGELOG.md`). `MSP_RC` over USB on 2026-12-09: LED on = AUX4 2000 µs (override off), LED off = 1000 µs (override on). On 2026-12-04 `override_active` followed SD on and off (§3).
- **Start-up warning (the safety pilot's condition, tested props off on 2026-12-09):** the EdgeTX switch warning for SD is on (model setup → Preflight Checks → S-Warning: D). Powering the radio on with SD at ground control (LED off) shows "Switch warning SD↓" until SD goes to the pilot position; with SD at the pilot position there is no warning. For this, SD's type in SYS → HARDWARE was changed from Toggle to 2POS (a Toggle switch never shows in the warning list); SA was left unchanged. The warning can be skipped with any key, so "SD in the pilot position" is also on the pre-arm checklist ([[Safety Rules]] #7).
- **If SD is left at ground control:** override only acts while the ESP sends RC, which starts after the operator's `a` and `STREAMING` (condition 3). With the ground quiet, Betaflight uses the radio's values (ADR-004). On 2026-12-04 the radio's yaw was back on the FC 1.56 s after a kill of the ground app, with SD still at ground control ([[E-stop Fault Runbook]] D2).
- **Throttle stage (direction agreed, not approved for flight):** the pilot arms, the ground climbs to 1 m through the throttle channel in ALTHOLD (Betaflight 2026.6.2 has no auto take-off), and ALTHOLD + POSHOLD hold. Mask **12** (throttle + yaw). The ground does not command throttle in flight until both conditions of 2026-11-06 hold: #134 (ALTHOLD within ±30 cm in the cage) and #200 (the MTF-02P height error measured). Bench tests props off only. What bounds the climb if the height reading is wrong must be shown before this stage; today's limits are `throttle_limit_percent = 60`, the pilot (SD to LED on, or SA), the cage and the 1 m marker ([[Safety Rules]] #19).
- **Pilot briefing:** "the throttle stick is ignored" holds only once throttle is in the mask. With today's mask 8 the pilot keeps the throttle.
- **`alt_hold_deadband` 20 → 40 (set 2026-12-09, `diff_all_2026-12-09_142221.txt`):** with `ap_hover_throttle = 1300` the ALTHOLD rest band goes from 1240–1440 µs to 1180–1580 µs, so the stick centre (1500) holds the height instead of climbing at about 0.32 m/s (checked against `alt_hold_multirotor.c` by BrunoBMFT). To check in the first cage flight (#239).

## 3. Consequences

- The bench plan in [[ESP_to_FC]] §11 is the gate before any override flight.
- REQ-SAF-007 (was SAF-07) (pilot awareness): telemetry `override_active` plus a switch-position convention. OSD element still open (FC-14).
- **2026-11-30 (#252):** `override_active` needs an `MSP_STATUS` under 500 ms old. With Betaflight's SERIAL task at 100 Hz it went 1–3 s stale while the ESP streamed RC, so it stayed UNKNOWN and `flight_interface` could only send zero setpoints. It is now kept fresh by the ESP's urgent status poll (#254) and the FC's `serial_update_rate_hz = 500` ([[ADR-009 ESP to FC Link|ADR-009]], entry 2026-11-30). With mask 8 and the SD switch (#236) the ON / OFF check passed on the drone on 2026-12-04 at 500 Hz (ON and OFF followed SD, never UNKNOWN).

## 4. Related pages

- [[ESP_to_FC]] §5, §8, §9 · [[Betaflight Setup]] · [[Decision Register]]

> 2026-10-20: requirement IDs renumbered to the `REQ-<cat>-NNN` scheme (see [[Requirements]], issue #57). Old IDs are kept in brackets. The decision is unchanged.

## 5. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **CRSF** | Crossfire serial protocol: the serial wire format between the ELRS receiver and the FC (UART2), and between the radio and its ELRS module. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **Telemetry** | Periodic data sent from a system to report state, measurements, or health. |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **REQ-SAF-001 to 008** | Safety requirements (old IDs SAF-01 to SAF-08) defined in ESP_to_FC §8 and registered in [[Requirements]]: independent ELRS path, pilot takeover, no arming from code. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **Kill switch** | SA on the RadioMaster, which is also the ARM switch: releasing it disarms and stops the motors ([[Radio Link Tests]] RL-12). |
| **Takeover switch** | The MSP Override switch on the radio: turning it off ends ground control, and from then on the drone takes commands only from the radio (ADR-010). It is **SD**, a 2-position switch on CH8 (AUX4): **LED on = pilot**, radio only; LED off = ground control may run (ADR-010 update 2026-12-09, #236). The radio warns at power-on unless SD is in the pilot position. |
| **Mask** | `msp_override_channels_mask`: which stick channels the ground controls (8 = yaw, 11 = roll+pitch+yaw, 15 = all four). |
| **Switch warning** | EdgeTX start-up check: at power-on the radio shows a warning and waits while a listed switch is not in its stored position. Set in model setup → Preflight Checks → S-Warning. A switch whose type is Toggle in SYS → HARDWARE never shows in the list. |
| **ALTHOLD rest band** | Betaflight 2026.6.2 Altitude Hold: throttle inside the band holds the height, above it climbs, below it descends. The band is `ap_hover_throttle` minus `alt_hold_deadband` % of the span below it, up to `ap_hover_throttle` plus `alt_hold_deadband` % of the span above it. Example with 1300 and 40: 1300 − 40 % × 300 = 1180 and 1300 + 40 % × 700 = 1580, so 1180–1580 µs (with 20: 1240–1440). |
