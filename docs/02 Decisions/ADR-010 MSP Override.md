---
title: ADR-010 — MSP Override for Setpoints
type: adr
status: accepted-with-conditions
date: 2026-10-12
updated: 2026-12-10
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
4. Staged masks: **8** (yaw) → **11** (roll+pitch+yaw, pilot on throttle) → **15** (all four, only with altitude hold or a validated altitude loop). *(Amended 2026-12-09: proposed stage **12**, throttle + yaw, for the throttle stage only; see the update of 2026-12-09 below.)*
5. Bump-free handover: the ground initialises setpoints from the pilot's current values (`MSP_RC`).
6. On 4.5.1: **props-off bench tests only** ([[ESP_to_FC]] §11) until the upgrade.

### Update 2026-10-23: kill switch and takeover switch (team decision)

The radio has two separate safety switches. The conditions above are unchanged.

- **Kill switch:** SA, which is also the ARM switch. Releasing SA disarms and stops the motors. Tested on the bench on 2026-10-22 ([[Radio Link Tests]] RL-12, GitHub #22).
- **Takeover switch:** the MSP Override switch (the "override switch" in condition 3). Turning it off ends ground control: from that moment until it is turned on again, the drone takes commands only from the radio. Its AUX channel is not mapped yet ([[Betaflight Setup]] §1). *(Mapped 2026-12-02: SD on CH8/AUX4, see the update of 2026-12-09.)* It stays out of the mask (condition 1).

### Update 2026-11-24: the takeover switch is SD, held (team decision, confirmed by the safety pilot)

> [!note] Only the "held / released" wording is replaced, by the update of 2026-12-09 below: SD is a 2-position switch, LED on = pilot, LED off = ground control. The rest of this entry still applies: the props-off checklist before any override flight (status in the 2026-12-09 update) and SD out of the override mask.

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

This replaces "held / released" of the 2026-11-24 update. Conditions 1–3, 5 and 6 are unchanged. Condition 4 gains a proposed stage, mask 12, for the throttle stage only (bullet "Condition 4 amended" below).

- **SD positions:** SD stays where it is put, like SA. **LED on = pilot**: MSP Override off, radio only (REQ-SAF-002). **LED off = ground control may run.** Pre-flight order: SD to the pilot position (LED on), then arm with SA ([[Safety Rules]] #7).
- **Set up on 2026-12-02, props off:** SD on CH8 (AUX4), MSP OVERRIDE (mode 50) on AUX4 at 900–1300 µs (`aux 4 50 3 900 1300 0 0`), `msp_override_channels_mask = 8` (yaw only, stage 1). In `diff_all_2026-12-03_175812.txt` (`drone/config/betaflight/2026.6.2/CHANGELOG.md`). `MSP_RC` over USB on 2026-12-09: LED on = AUX4 2000 µs (override off), LED off = 1000 µs (override on). On 2026-12-04 `override_active` followed SD on and off (§3).
- **Start-up warning (the safety pilot's condition, tested props off on 2026-12-09):** the EdgeTX switch warning for SD is on (model setup → Preflight Checks → S-Warning: D). Powering the radio on with SD at ground control (LED off) shows "Switch warning SD↓" until SD goes to the pilot position; with SD at the pilot position there is no warning. For this, SD's type in SYS → HARDWARE was changed from Toggle to 2POS (a Toggle switch never shows in the warning list); SA was left unchanged. The warning can be skipped with any key, so "SD in the pilot position" is also on the pre-arm checklist ([[Safety Rules]] #7).
- **Before any override flight: the props-off checklist of 2026-11-24, status on 2026-12-09** (REQ-SAF-002, REQ-SAF-004, REQ-SAF-005, [[Safety Rules]] #14):
  - Passed: SD on CH8 (AUX4) and the MSP OVERRIDE range are saved in `diff all` (set 2026-12-02, `diff_all_2026-12-03_175812.txt`). AUX4 is not in mask 8.
  - Passed: SD in the pilot position ends ground control. `MSP_RC` readback props off: LED on = AUX4 2000 µs (override off), LED off = 1000 µs (2026-12-09). `override_active` followed SD on and off (2026-12-04).
  - Passed: the start-up warning for SD (2026-12-09).
  - Open: takeover while the ESP is crashed, flooding the UART or rebooting (REQ-SAF-005, fault injection in [[ESP_to_FC]] §11). Moved to #104, to pass before Phase 4 (BrunoBMFT, 2026-12-09).
  - Open: the safety pilot's sign-off on these results.
  - Until both open items pass, MSP Override stays bench-only, props off ([[Safety Rules]] #14).
- **If SD is left at ground control:** override only acts while the ESP sends RC, which starts after the operator's ARM (`a` in `ground_link.py`, or `flight_interface`'s ARM) and `STREAMING` (condition 3). If the ground goes quiet, the ESP's link failsafe sends neutral for 1 s and then stops, and after Betaflight's 300 ms freshness guard the FC uses the radio's values ([[ADR-004 ESP Failsafe|ADR-004]]). Measured props off with SD still at ground control: the radio's yaw was back on the FC 1.56 s after `docker kill` of `flight_interface` on 2026-12-09 ([[E-stop Fault Runbook]] D3, #289), and 1.56–1.57 s after `k` in `ground_link.py` on 2026-12-04 (D2, rehearsal #259 and dry run). **This only happens when the ground goes quiet.** After a Wi-Fi failsafe where the Wi-Fi comes back, the ground node keeps streaming at 50 Hz, so the ESP holds yaw at neutral until RESUME or override off ([[ADR-004 ESP Failsafe|ADR-004]] §2.6, 2026-11-13). While that hold is on, the pilot's yaw stick does nothing: the pilot gets yaw back by moving SD to the pilot position (LED on) (pilot briefing).
- **Throttle stage (direction agreed, not approved for flight):** the pilot arms, the ground brings the drone up through the throttle channel to a height below the 1 m marker (0.8 m proposed), and ALTHOLD + POSHOLD then hold it. Betaflight 2026.6.2 has no auto take-off. ALTHOLD is engaged only from a steady hover, never during the climb ([[Safety Rules]] #19; the 2026-11-06 update records ALTHOLD that kept climbing when it was engaged mid-climb). How the ground climbs from the floor to that hover is still open. It must be designed and reviewed by the safety pilot before this stage. If this stage and [[Safety Rules]] #19 disagree, #19 wins. Mask **12** (throttle + yaw). The ground does not command throttle in flight until both conditions of 2026-11-06 hold: #134 (ALTHOLD within ±30 cm in the cage) and #200 (the MTF-02P height error measured). Bench tests props off only. What bounds the climb if the height reading is wrong must be shown before this stage; today's limits are `throttle_limit_percent = 60`, the pilot (SD to LED on, or SA), the cage and the 1 m marker, where the second person calls "disarm" ([[Safety Rules]] #19).
- **Condition 4 amended (proposed, not approved for flight):** condition 4 gains a proposed stage **12** (throttle + yaw: bit 2 throttle = 4, bit 3 yaw = 8, 4 + 8 = 12), next to 8 → 11 → 15. It is used only for the throttle stage above: it builds on the throttle-only proposal of 2026-11-06 (mask 4) and keeps yaw from stage 8, while the pilot keeps roll and pitch. As with 15, the ground commands throttle only in ALTHOLD. Mask 12 is for props-off bench tests only. It is not set for flight until #134 and #200 hold, the neutral-throttle question of [[ESP Link State Machine]] is decided (#104), and the team and the safety pilot accept it in a new dated entry here. Until then the flight stages stay 8 → 11 → 15, the FC mask stays 8, and `flight_interface` accepts only 8, 11 and 15 (`MASKS` in `esp_backend.py`, the `mask` check in `link_node.py`); using 12 needs a code change and an [[ADR-025 flight_interface Ground Node|ADR-025]] entry.
- **Pilot briefing:** "the throttle stick is ignored" holds only once throttle is in the mask. With today's mask 8 the pilot keeps the throttle.
- **`alt_hold_deadband` 20 → 40 (set 2026-12-09, `diff_all_2026-12-09_142221.txt`):** Betaflight compares the throttle command **after the throttle curve** (`thr_hover = 30`, `thr_expo = 80`, `thr_mid` 50 by default) with a rest band around `ap_hover_throttle = 1300`. With 40 the band goes from 1240–1440 to 1180–1580 in command units, about 1345–1710 µs → 1245–1805 µs of stick. The stick centre (1500 µs) gives a command of about 1297, inside both bands, so it holds the height with 20 and with 40. The earlier "climbs at about 0.32 m/s with 20" left the throttle curve out. What 40 gives is a wider band to rest the stick in. Outside the band the rate grows linearly up to `alt_hold_climb_rate` × 10 cm/s at full stick (30 is in dm/s, so 3 m/s), and the same rate downwards just above `min_check` (1050 µs); below 1050 µs the stick does not move the target height. Calculated from the 2026.6.2 source (`alt_hold_multirotor.c`, `rc.c`), not measured. To check in the first cage flight (#239).

### Update 2026-12-10: mask 111, the ground takes off and holds (software owner, #236)

- **Why:** the #236 goal was that with SD at ground control the ground PC flies and the radio does nothing except SA; the 2026-12-09 set-up (mask 8) left throttle, roll, pitch and the mode switches with the radio. Found on 2026-12-10, props off: moving the throttle stick with SD at ground control spun the motors up.
- **Mask 111** (bits 0 roll, 1 pitch, 2 throttle, 3 yaw, 5 AUX2 ANGLE, 6 AUX3 ALTHOLD + POS HOLD: 1 + 2 + 4 + 8 + 32 + 64 = 111). Outside the mask: AUX1 (SA, arm) and AUX4 (SD, this switch), as condition 1 requires. With SD at ground control (LED off) the radio's sticks and SC have no effect while the ESP sends RC; with SD at pilot (LED on) only the radio flies.
- **The ground's take-off and hold:** `SETPOINT.flags` `HOLD` (Protocol Spec v1.7) puts AUX3 at 2000 µs (ALTHOLD + POS HOLD with the MTF-02P, ADR-016); `drone/tools/bench/pc_hold.py` climbs through the ALTHOLD throttle band to the target (1.0 m), holds, and lands on command. The ESP firmware accepts ARM only with mask 111, and sends `FC_TELEMETRY` (0x82) at 10 Hz so the ground sees height, the FC's channels (SD and SA positions), motors, modes and battery without USB.
- **Link lost with `HOLD`:** the ESP holds the drone where it is until the pilot takes over ([[ADR-004 ESP Failsafe|ADR-004]] §2.7).
- **Order:** props-off bench test first (the FC `msp_override_channels_mask = 111`, a new `diff all`); the first flight is in the cage (#239), with the safety pilot at the radio. This replaces the staged masks 8 → 11 → 15 and the proposed 12 of condition 4 for this drone.

## 3. Consequences

- The bench plan in [[ESP_to_FC]] §11 is the gate before any override flight.
- REQ-SAF-007 (was SAF-07) (pilot awareness): telemetry `override_active` plus a switch-position convention (SD: LED on = pilot, update 2026-12-09). OSD element still open (FC-14).
- **2026-11-30 (#252):** `override_active` needs an `MSP_STATUS` under 500 ms old. With Betaflight's SERIAL task at 100 Hz it went 1–3 s stale while the ESP streamed RC, so it stayed UNKNOWN and `flight_interface` could only send zero setpoints. It is now kept fresh by the ESP's urgent status poll (#254) and the FC's `serial_update_rate_hz = 500` ([[ADR-009 ESP to FC Link|ADR-009]], entry 2026-11-30). With mask 8 and the SD switch (#236) the ON / OFF check passed on the drone on 2026-12-04 at 500 Hz (ON and OFF followed SD, never UNKNOWN).
- **2026-12-10 (#257, bench 2026-12-02):** `msp_override_failsafe = OFF` is now checked on the drone, props off, not only in the source: with MSP Override on (mask 8, SD at ground control) and the ELRS TX off, the FC entered RX failsafe and disarmed (DROP) 1.35 s after RXLOSS, the same as with override off ([[E-stop Fault Runbook]] §6, D8; FC-10 and F4 in [[ESP_to_FC]]).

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
| **Mask** | `msp_override_channels_mask`: which stick channels the ground controls (8 = yaw, 11 = roll+pitch+yaw, 15 = all four; 12 = throttle+yaw, proposed for the throttle stage, props-off bench only, update 2026-12-09). |
| **Switch warning** | EdgeTX start-up check: at power-on the radio shows a warning while a listed switch is not in its stored position. It can be dismissed with any key, so it is a reminder, not an interlock: the SD pre-arm check ([[Safety Rules]] #7) still applies. Set in model setup → Preflight Checks → S-Warning. A switch whose type is Toggle in SYS → HARDWARE never shows in the list. |
| **ALTHOLD rest band** | Betaflight 2026.6.2 Altitude Hold: a throttle command inside the band holds the height, above it climbs, below it descends. The rate grows linearly from 0 at the band edge to `alt_hold_climb_rate` × 10 cm/s at the end of the range (30 → 3 m/s). The band is `ap_hover_throttle` minus `alt_hold_deadband` % of the span below it (to 1000), up to `ap_hover_throttle` plus `alt_hold_deadband` % of the span above it (to 2000). Example with 1300 and 40: 1300 − 40 % × 300 = 1180 and 1300 + 40 % × 700 = 1580, so 1180–1580 (with 20: 1240–1440). These are command values after the throttle curve, not stick µs: on this drone (`thr_hover = 30`, `thr_expo = 80`) 1180–1580 is about 1245–1805 µs of stick, and the stick centre (1500 µs) gives about 1297. |
