---
title: ADR-004 — ESP Link Failsafe
type: adr
status: accepted
date: 2026-10-12
updated: 2026-12-16
project: SEA autonomous drone
aliases:
  - D04
  - D04 ESP Failsafe
tags:
  - adr
  - safety
  - esp8266
---

# ADR-004 — ESP Link Failsafe

> [!success] Status: ACCEPTED (team, 2026-10-12). The numbers are *initial* values, to be confirmed by measurement.
> Gives initial values for **OD-06/OD-07**, partly resolves **OD-12**, and resolves **OD-13** in [[PC_to_ESP]]. Related to **FC-11/FC-13** in [[ESP_to_FC]].

## 1. Context

- The Module 1 rule says the real-time side must reach a safe state **without Linux being alive**.
- On Betaflight **4.5.1**, MSP Override values are **held indefinitely** if the sender stops. This is confirmed by the Betaflight guide quoted in [[ESP_to_FC]] §3.1 and in the 4.5.1 source ([[Verified Facts and Sources]]).
- **Pilot takeover remains the only guaranteed mitigation** ([[ESP_to_FC]] FC-11). This ADR is defence in depth, not a replacement for it.

## 2. Decision

**Trigger:** no *accepted* control message for **`T_loss` = 250 ms** (initial value, about 12 missed packets at 50 Hz). Confirm with the OD-07 method: just above the worst gap seen in normal operation.

**Action in `LINK_FAILSAFE`:**

| Betaflight version | ESP action | Result |
|---|---|---|
| 4.5.1 | Keep streaming **neutral** values (roll/pitch/yaw 1500). Throttle is not overridden (pilot owns it, [[ADR-010 MSP Override\|ADR-010]]). | Drone levels in Angle mode. The pilot holds altitude and takes over. |
| 2026.6.2 | Neutral for 1 s, then **stop sending** while the ground is quiet (neutral again while a live ground streams, §2.6, 2026-11-13) | After 300 ms, Betaflight's freshness guard falls back to the ELRS sticks |

**Resume:** never automatic. The ground sends `RESUME_REQUEST` inside a valid session, then streams neutral setpoints for ≥ 500 ms before control returns ([[ESP Link State Machine]]).

### 2.1 Link-loss safe state (clarification, 2026-10-20)

The decision above is unchanged. This entry fixes what "safe" means for the **ESP link** failsafe (the open point in OD-12):

- On link loss the drone **holds its position**: the ESP keeps neutral sticks (roll/pitch/yaw 1500, throttle left to the pilot), as in the table above. The drone does **not** land or return by itself.
- The **pilot takes over with the radio** (ELRS and the override switch). This stays the only guaranteed mitigation.
- This is **not** Betaflight's own RX failsafe (`failsafe_procedure` = DROP on ELRS radio loss, layer 1 below). That one is a different failsafe and is not changed here ([[Betaflight Setup]] §5).

### 2.2 Update 2026-10-23: no position hold

The decision is unchanged. This entry corrects the wording of §2.1:

- "Holds its position" in §2.1 means **attitude hold only**. The ESP keeps neutral sticks and Betaflight levels the drone in Angle mode. There is no position sensor and no position hold, so the drone **can drift**. The pilot takes over with the radio and owns the throttle.
- `T_loss` stays at the initial **250 ms**. The link-loss measurements of 2026-10-19 are being redone after hardware problems (GitHub #30). A new value needs its own dated entry here.
- The E-stop, the kill switch and the takeover switch are defined in [[Safety Rules]] §3 and in [[ADR-010 MSP Override|ADR-010]] (update 2026-10-23).

### 2.3 `T_loss` measured (2026-10-23)

The decision is unchanged. ESP-S1-05 on 2026-10-23 (custom ESP firmware, soldered link, production AP, short range, 3 × 10 min at 50 Hz) measured a worst silence of **203 ms** and no silence over 250 ms ([[ESP Bench Test Plan]] §4). By the OD-07 method, **`T_loss` = 250 ms is confirmed at short range**. ESP-S1-09 at the real distance can still change it; if it does, it gets a new dated entry here.

### 2.4 `T_loss` at the cage distance (2026-10-23)

The decision and the value are unchanged: **`T_loss` stays at 250 ms**. ESP-S1-09 (cage, PC in the coding room, 3 × 10 min) measured longest silences of 272, 343 and 247 ms, so the ESP failsafe would have fired 1, 11 and 0 times. Run 2 followed run 1 with the drone on for more than 30 minutes and more interference. The team takes it as the expected worst case, because the drone will not be that far for that long in flight. A trip is safe by design (neutral sticks, pilot takes over), so the occasional trip at range is accepted rather than raising `T_loss` ([[ESP Bench Test Plan]] §4).

### 2.5 `T_fresh` set (2026-11-03)

The decision and `T_loss` = 250 ms are unchanged. The protocol review of 2026-11-03 (#97) set **`T_fresh` = 150 ms** as a separate timer (OD-06, [[Protocol Spec v0]] §7.2). A setpoint older than 150 ms is replaced by neutral sticks, and the next valid setpoint is used at once, with no failsafe and no handshake. Only `T_loss` enters `LINK_FAILSAFE`. The ground streams `SETPOINT` at 50 Hz at all times (`mode 0` when there is no gesture), so an operator who does not gesture never triggers the failsafe.

### 2.6 Neutral again while a live ground streams (2026-11-13, #188)

The trigger, `T_loss` and the first second of neutral are unchanged. On 2026.6.2 the output after that second changes:

- **Before:** nothing is sent to the FC until ARM or RESUME succeeds.
- **Now:** nothing is sent while the ground is quiet, as before; **while a live ground sends `SETPOINT`s** (one accepted within `T_fresh`), the ESP sends **neutral** RC again. That covers the RESUME neutral run in `LINK_FAILSAFE` and a new session in `SESSION_IDLE` after a crashed ground. It is never the ground's sticks: those come back only after ARM or RESUME OK.

**Why:** #188 makes ARM and RESUME wait for the FC to acknowledge `MSP_SET_RAW_RC` continuously for 1 s. With no RC sent after a failsafe there would be no acks, so RESUME (and ARM in a new session) would be refused forever. With neutral RC flowing while the ground is back, the check measures the real path: the ground is back, its neutral reaches the FC, and the FC takes it. Option A of the #188 comment of 2026-11-13; B (restart only on a refused request) and C (no RC check after a failsafe) were not taken.

**What it asks of the ground:** after a failsafe, stream neutral `SETPOINT`s for ≥ 1 s before ARM or RESUME; on result 4, keep streaming and the **operator** retries (or `flight_interface` holds the operator's request until it has streamed long enough). The ground never sends ARM or RESUME on its own (REQ-SAF-023). A ground that sends HELLO then ARM at once is refused with 4 until then (the `flight_interface` ESP backend, #103 / PR #187, follows this).

**What it changes for Betaflight (confirmed by the safety pilot 2026-11-13 on PR #191: option A):** while the ground streams, Betaflight sees MSP RC again, so the MSP override channels (mask 8 = yaw) are held at neutral by the ESP instead of falling back to the radio sticks after 300 ms. With the ground quiet, the fallback to the radio is as before. The override switch on the radio and the safety pilot still win. Because the ground node streams at 50 Hz all the time, after any failsafe where the Wi-Fi comes back, yaw is held at neutral until RESUME or override off (pilot briefing). **Condition:** this firmware does not fly until the override switch check and the failsafe re-test in #189 are done (BrunoBMFT, review of PR #191).

### 2.7 Hold until the pilot takes over, with `HOLD` (2026-12-10, #236)

**Decision (software owner, 2026-12-10):** when the ESP leaves `STREAMING` (link loss, the ground's own stop, `BYE` or a session switch) and the last accepted `SETPOINT` was mode 1 with `SETPOINT.flags` `HOLD` (Protocol Spec v1.7), the ESP does **not** send neutral and does **not** stop RC. It keeps sending the **hold output**: roll, pitch and yaw centred, throttle 1500 µs and AUX3 2000 µs, so Betaflight ALTHOLD and POS HOLD keep the drone where it is. The same output replaces neutral while a `HOLD` setpoint is stale (`T_fresh` to `T_loss`), so the throttle is never cut. It lasts until the **pilot takes over** (SD to pilot, LED on: the FC ignores the ESP's channels) and lands with the radio, or a new session's ARM OK. The ESP sends `EVENT` `0x0105` once, and the ground's screen shows "LINK LOST - PILOT TAKES OVER" (`drone/tools/bench/pc_hold.py`).

**Why:** with mask 111 (#236) the ground flies the throttle. The neutral output of §2 is a throttle cut, which at 1 m drops the drone. Holding the position keeps it safe until the pilot acts.

**Without `HOLD`, nothing changes:** neutral for 1 s, then stop (§2, §2.6). This updates §2.2 ("no position hold") for `HOLD` setpoints only.

**Limits:** the hold relies on Betaflight's ALTHOLD and POS HOLD with the MTF-02P (ADR-016), checked props off first; if the ESP itself stops (crash, power), Betaflight falls back to the radio's sticks after its MSP override timeout, so the pilot keeps the throttle stick at centre while the ground flies. SA (disarm) always wins.

### Update 2026-12-16 (proposed): no RC after a boot until the FC is seen disarmed (#236, PR #320 review)

- **What the old text allowed:** after `boot_done` the ESP is in `NO_SESSION` and `fc_output()` sends neutral (throttle 1000 µs, AUX3 low, `link.cpp`). An ESP that reboots in the air has forgotten the hold of §2.7, so with mask 111 and SD at the ground control the FC took that throttle 1000 and the drone dropped. A new session does not help: it is neutral too until ARM and the first setpoint. With mask 8 this only touched yaw. Found by a team review on PR #320 (2026-12-15), from the code.
- **Now (from firmware `sd-gw 0.3.1`):** after a boot `fc_output()` sends nothing until the FC has been seen disarmed once (`set_fc_armed(0)`: an `MSP_STATUS` under 500 ms old saying disarmed). An ESP that reboots in the air stays silent, and Betaflight goes back to the radio after its MSP override freshness: each overridden channel takes the receiver's value once the last MSP RC frame is older than 300 ms (`RX_MSP_RC_FRAME_FRESH_MS`, `rx/msp.c` L50 and L79-L88; `rx/msp_override.c` L38, Betaflight 2026.6.2). With mask 111 that includes the throttle and AUX3, so what the drone does then depends on the radio: throttle stick at centre and the ALTHOLD switch on keep it holding; a low throttle stick drops it. On the bench the FC is disarmed at power-up, so RC starts as before. Test: `LinkTest.AfterABootNothingGoesToTheFcUntilItIsSeenDisarmed`.
- **Cost:** an ESP reboot while armed on the ground sends no RC until the pilot disarms with SA. ARM is then refused as "the FC does not acknowledge RC" (`rc_accepted`), with no event naming the cause.
- **Still to test props off:** two cases instead of one "ESP crash": the ESP stays dead, and the ESP reboots with SD left at the ground control (the FC goes back to the radio in both). Precondition at the radio for both: throttle stick at centre, ALTHOLD switch on.

## 3. Safety layers (inner → outer)

1. Betaflight ELRS failsafe (radio loss → Stage 1 → Stage 2).
2. Betaflight MSP freshness guard (2026.6.x only).
3. This ESP link failsafe.
4. Ground `flight_interface` watchdog (lifecycle E-stop).
5. **Safety pilot + ELRS switch: always wins.**

## 4. Consequences

- On 4.5.1, if the **ESP itself** crashes, layer 3 is gone and the FC holds the last values. That is why [[ADR-014 Betaflight Version|ADR-014]] upgrades Betaflight, and why override flights wait for the upgrade.
- What counts as "safe" stays a flight-safety judgement for the team (OD-12).

### 4.1 Implementation

The protocol library holds the timers of §2.5 and the first second of the 2026.6 output as constants in `link.hpp`:

```cpp
// excerpt: link timers (ADR-004)
constexpr std::uint32_t kTLossMs = 250;  // no accepted control -> LINK_FAILSAFE
constexpr std::uint32_t kTFreshMs = 150; // older setpoint -> neutral sticks
...
constexpr std::uint32_t kFailsafeNeutralMs = 1000; // 2026.6: neutral, then stop
                                                   // while the ground is quiet
```
Source: [`drone/lib/protocol/include/sd/link.hpp` L27–28 and L32–33](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/lib/protocol/include/sd/link.hpp#L27-L33) @ `ce9e919`

After that second the ESP stops sending while the ground is quiet and sends neutral again while a live ground streams (§2.6, #188).

## 5. Related pages

- [[ESP_to_FC]] §9 (F1–F9) · [[PC_to_ESP]] §7 · [[ESP Link State Machine]] · [[Safety Rules]]

## 6. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **ESP8266** | The Wi-Fi microcontroller of the drone's ESP module (an ESP-12F). It bridges the ground PC to the FC over UART4. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **Angle mode** | Betaflight mode where the sticks command a tilt angle; centred sticks level the drone. It does not hold position: the drone can drift. |
| **E-stop** | Emergency stop: when something fails, the drone is brought to a safe stop, in the air or on the ground. The faults it must cover are in [[Testing Strategy]] §2. |
| **MSP Override** | Betaflight feature that lets MSP supply the values of selected RC channels, while ELRS stays the primary receiver (ADR-010). |
| **STREAMING** | ESP link state in which ground setpoints are being forwarded to the FC ([[ESP Link State Machine]]). |
| **T_loss** | The ESP link-failsafe timeout: no accepted control message for this long enters LINK_FAILSAFE (initial 250 ms, ADR-004). |
| **ARM / RESUME** | `ARM_CONTROL_REQUEST` / `RESUME_REQUEST`: the operator asks the ESP to pass the ground's sticks on the masked axes to the FC. Neither arms the motors. |
| **LINK_FAILSAFE** | ESP state after `T_loss` without an accepted control message. Left through `RESUME_REQUEST`, a confirmed new session, or a `BYE` (to NO_SESSION, the ADR-004 output continues) ([[ESP Link State Machine]]). |
| **SESSION_IDLE** | ESP link state: a session is open and control is off; the ESP sends neutral frames to the FC, except after a switch or `BYE` from control, when the ADR-004 output runs until ARM OK ([[ESP Link State Machine]] §1.1). |
| **T_fresh** | Setpoint freshness timeout: a setpoint older than this (150 ms) is replaced by neutral sticks, with no failsafe ([[Protocol Spec v0]] §7.2). |
| **Mask** | `msp_override_channels_mask`: which stick channels the ground controls (8 = yaw, 11 = roll+pitch+yaw, 15 = all four, [[ADR-010 MSP Override\|ADR-010]]). |
| **RC** | Radio-control channel values (here the 8 AETR channels sent to the FC with `MSP_SET_RAW_RC`). |
