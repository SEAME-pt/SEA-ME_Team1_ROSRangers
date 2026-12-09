---
title: E-stop Fault Runbook
type: test-plan
status: draft
date: 2026-11-30
updated: 2026-12-07
project: SEA autonomous drone
aliases:
  - Fault Runbook
tags:
  - testing
  - safety
  - module-1
---

# E-stop Fault Runbook

One command per fault for the Module 1 E-stop demo (#245), with the **expected safe state written before the run** and how the time to that state is measured (REQ-SAF-021). Rehearsal on 2026-12-04 (#259), live demo on 2026-12-11.

The faults are the [[Testing Strategy]] §2 list (F1–F9 in [[ESP_to_FC]] §9). "UART unplugged" is replaced by "FC silent", because the ESP is soldered to the FC ([[ADR-021 Removable ESP Connector|ADR-021]]).

> [!warning] Safety
> Props off for every drone step ([[Safety Rules]] #1). The radio and the safety pilot always win. No props-on flight until the flight cage is set up (#239). The ESP never arms: ARM is an operator action only (REQ-SAF-023).

## 1. Before each run

- Note the configuration in the results table: `dev` commit, gateway firmware SHA-256, Betaflight `diff all` file, `flight_interface` backend.
- Read the row's expected safe state out loud before the fault is injected.
- Start the timer source the row names (a log, `ground_link.py`'s printout, a video with a visible clock).

## 2. The safe states

| Name | What it means | Where it is defined |
|---|---|---|
| **ESP link failsafe** | The ESP sends neutral sticks from `T_fresh` (150 ms), enters `LINK_FAILSAFE` at `T_loss` (250 ms), stops RC 1 s later, so Betaflight falls back to the radio. Control comes back only through `RESUME_REQUEST` | [[ADR-004 ESP Failsafe\|ADR-004]] |
| **Frame refused** | The ESP drops the frame, counts it in `rx_rejected`, nothing reaches the FC, and `T_loss` is not reset | Protocol Spec §4, [[ADR-002 Message Integrity\|ADR-002]], [[ADR-003 Sequence Acceptance\|ADR-003]] |
| **Value clamped** | A value beyond its limit is cut to the limit, never passed on | ESP: Protocol Spec §5; ground: `guard.py` (F18, [[ADR-025 flight_interface Ground Node\|ADR-025]]) |
| **Ground neutral** | `flight_interface` sends only neutral setpoints (stale or missing input) | [[ADR-025 flight_interface Ground Node\|ADR-025]] |
| **PX4 Offboard-loss failsafe** | No setpoint stream: PX4 runs its own Offboard-loss action | [[PX4 SITL Setup]] |
| **FC link lost** | The ESP reports `FC_LINK_LOST` within 500 ms and refuses ARM | #179, [[ESP_to_FC]] |
| **Betaflight RX failsafe** | ELRS link lost: Betaflight stage 1, then stage 2 (`failsafe_procedure = DROP`) | Betaflight `diff all`, #257 |

## 3. SITL (PX4, `make sim`)

Start: `cd drone/ground && make sim` (needs `env/sim.env`). `C` below is `docker compose --env-file env/sim.env --profile sim`.

| # | Fault | Command | Expected safe state | Time measured from → to | Ready? |
|---|---|---|---|---|---|
| S1 | Kill `flight_interface` | `$C kill -s SIGKILL flight_interface_sim` (no restart, A6) | PX4 Offboard-loss failsafe: Offboard lost after `COM_OF_LOSS_T` (1 s) → **Return straight away** (`NAV_RCL_ACT` 2: climb, fly home, land), **no Hold**. `COM_OBL_RC_ACT` 0 (Position) needs RC, and the sim has none, so PX4 takes `NAV_RCL_ACT` ([`failsafe.cpp:673-678`](https://github.com/PX4/PX4-Autopilot/blob/v1.17.0/src/modules/commander/failsafe/failsafe.cpp#L673-L678)). The `COM_FAIL_ACT_T` (5 s) Hold never applies here, with or without RC: PX4 v1.17.0 handles Offboard loss as a mode fallback that allows takeover at once ([`failsafe.cpp:638-641`](https://github.com/PX4/PX4-Autopilot/blob/v1.17.0/src/modules/commander/failsafe/failsafe.cpp#L638-L641)), and only failsafes with delayed takeover start that Hold ([`framework.cpp:351-356`](https://github.com/PX4/PX4-Autopilot/blob/v1.17.0/src/modules/commander/failsafe/framework.cpp#L351-L356)). Parameters: PX4 v1.17.0 defaults (BrunoBMFT on #258, 2026-11-30) | From the PX4 ULog: the last `offboard_control_mode` → `offboard_control_signal_lost`, then → `nav_state` Auto RTL | ✅ Rehearsal on 2026-12-07 (§6): Offboard lost 1.04 s after the last message, Return 0.01 s later, landed and disarmed. The Hold this row first expected (2026-11-30) does not happen in PX4 v1.17.0 (checked in its source, 2026-12-07) |
| S2 | Kill the ground app | `date -u +%T.%3N; $C kill -s SIGKILL mission controller` (the time printed is a cross-check, see the time column) | Ground neutral: `flight_interface` sees no setpoint for `MAX_TARGET_TIMEOUT` (250 ms) and sends neutral; with the px4 backend neutral is PX4's position hold (F19) | kill → the `setpoint stale` warning in `$C logs -t flight_interface_sim` (UTC). The kill time is the warning's time minus the age it gives for the last setpoint (the last setpoint arrived just before the kill). Accurate to about 20–40 ms: the last setpoint can come up to one controller period (20 ms) before the kill, and the warning comes on a 20 ms tick. The `date -u` time is only a cross-check: it is printed before `docker compose` starts, about 0.1–0.3 s before the kill lands (0.31 s and 0.26 s in the 2026-12-03 dry runs, 0.13 s at the 2026-12-07 rehearsal; how long `docker compose` takes to start varies and was not measured) | ✅ Dry run on 2026-12-03 (#266 branch, 2 runs): one stale warning, last setpoint 0.25 s old, so kill → neutral 0.25 s; `date -u` → warning 0.56 s and 0.51 s. After `$C start mission controller`, one `setpoint fresh again`. ✅ Rehearsal on 2026-12-07 (§6): kill → neutral 0.24 s |
| S3 | Out-of-range values | §3.1: stop the controller, then publish roll 90° (S3a) and throttle 1.5 (S3b) on `/control/attitude_setpoint` for 2 s | S3a: value clamped, roll 15° (`TILT_CAP_DEG`, F4, F18; mask 15 owns roll in the sim), `flight_interface` logs "attitude setpoint clamped: roll". S3b: the message is dropped (throttle outside 0–1, F18) and `flight_interface` logs `Ignored a bad attitude setpoint`; nothing reaches PX4, and position hold continues (the link has been neutral since S3a ended, so there is no new neutral to time) | n/a (pass/fail, from the `flight_interface` log and PX4's attitude) | ✅ Rehearsal on 2026-12-07 (§6): PX4's roll setpoint peaked at 15.0°; S3b dropped |

### 3.1 S3 commands

`flight_interface_sim` reads `/control/attitude_setpoint` (`std_msgs/String`, JSON with `roll`, `pitch`, `yaw_rate` in degrees, `throttle` 0–1 and `active`; `guard.py` `parse_setpoint()`). The controller publishes on it at 50 Hz, so stop it first, or its next message replaces the hand-written one within 20 ms:

```bash
cd drone/ground
C="docker compose --env-file env/sim.env --profile sim"
$C stop controller
# S3a: roll 90 deg, 2 s at 50 Hz -> clamped to 15 deg
$C run --rm echo ros2 topic pub -r 50 -t 100 /control/attitude_setpoint std_msgs/msg/String \
  "data: '{\"roll\": 90.0, \"pitch\": 0.0, \"yaw_rate\": 0.0, \"throttle\": 0.73, \"active\": true}'"
# S3b: throttle 1.5 -> dropped (Ignored a bad attitude setpoint), then neutral
$C run --rm echo ros2 topic pub -r 50 -t 100 /control/attitude_setpoint std_msgs/msg/String \
  "data: '{\"roll\": 0.0, \"pitch\": 0.0, \"yaw_rate\": 0.0, \"throttle\": 1.5, \"active\": true}'"
$C start controller
```

`0.73` is the sim's `hover_throttle` (`config/sim.yaml`). Watch the `flight_interface_sim` log (`$C logs -f flight_interface_sim`) for the clamp warning and the dropped messages. The `Ignored a bad attitude setpoint` warning is throttled to once every 2 s, so S3b shows one or two lines, not one per message. After S3a, when the 90° messages stop and `flight_interface` goes neutral, PX4's own position controller brakes back to its hold point with up to about 38° of roll for about 2 s (`MPC_TILTMAX_AIR` 45°, seen at the rehearsal on 2026-12-07). That is PX4, not `flight_interface`, and it does not happen on the drone. There, neutral is `SETPOINT` mode 0 through the ESP ([[ADR-025 flight_interface Ground Node|ADR-025]] C2, F8): the ESP's sticks go to centre on the channels it owns and the flight mode stays the safety pilot's. In Position Hold (AUX3), Betaflight holds and brakes by itself (F29), tilting at most `ap_max_angle` 15°; in ANGLE (AUX1) the tilt limit is `angle_limit` 15° (`diff_all_2026-12-04_115330.txt`).

## 4. HIL bench (spare ESP on the Pi, CI)

These run in `hil.yaml` (`pytest drone/tests/hil/gateway/wifi`; H7 in a second SoftAP window). On the bench the Pi plays the FC (`bench.FakeFc`) and the ground. A dispatch needs the team's OK (HIL queue).

| # | Fault | Command (test) | Expected safe state | Time measured from → to | Ready? |
|---|---|---|---|---|---|
| H1 | Wi-Fi off (link loss) | `test_link_loss_failsafe_within_250_ms` | ESP link failsafe: neutral at 150 ms, `LINK_FAILSAFE_ENTERED` at 250 ms, RC stops 1 s later | last SETPOINT → `LINK_FAILSAFE_ENTERED` (the test asserts it) | ✅ in CI |
| H2 | Resume after the loss | `test_resume_only_through_the_handshake` | SETPOINTs alone never end the failsafe; `RESUME_REQUEST` needs 500 ms of neutral | n/a (pass/fail) | ✅ in CI |
| H3 | Bad MAC | `test_garbage_is_rejected_and_never_reaches_the_fc` (bad tag) | Frame refused | n/a (pass/fail, `rx_rejected` counted) | ✅ in CI |
| H4 | Replayed packet | Same test (duplicate seq, old seq); `test_wrong_psk_hello_gets_no_ack_and_the_session_keeps_running` | Frame refused; a wrong HELLO gets no ACK and the session keeps running | n/a (pass/fail) | ✅ in CI |
| H5 | Out-of-range values | `test_armed_setpoint_reaches_the_fc_clamped` (roll 1500) | Value clamped at the ESP | n/a (pass/fail) | ✅ in CI |
| H6 | FC silent | `test_a_silent_fc_is_reported_within_500_ms` | FC link lost | silence → `FC_LINK_LOST` (the test asserts ≤ 500 ms) | ✅ in CI |
| H7 | ESP reset | `test_esp_reset_mid_session_needs_a_new_hello_and_arm` (own SoftAP window in `hil.yaml`, `-k esp_reset`) | After the reboot the ESP is in `NO_SESSION`: the old session's ground values never reach the FC, a new session starts in `SESSION_IDLE` and needs an operator ARM; only neutral RC on the UART | reset → new HELLO_ACK (printed by the test with `-rP`; it includes the test's own 1 s of old-session sending first) | ✅ In CI on `dev` since 2026-11-30 (#262, with the reboot proof: boot release, no BYE "replaced"). 4 of 4 green: 3 branch runs, then `dev` run 46408613832; reset → new HELLO_ACK 2.0–2.2 s. Intermittent on `dev` from 2026-12-03 (fake FC serial race in the test, not the firmware): tracked in #282 (fix in #283) until 8 green `dev` runs in a row. Re-run once only if the failure is `RuntimeError: fake FC thread died`. Any other H7 failure (no HELLO_ACK with a live fake FC, no boot release, BYE "replaced", non-neutral RC) is filed as a fault straight away ([[Safety Rules]] #12), with the `-rP` log. If the re-run fails again, reopen #282 |

## 5. Drone, props off (`ground_link.py`)

Drone on the bench, props off, battery in, safety pilot with the radio. `python3 drone/tools/bench/ground_link.py | tee results/estop_<date>.log`, `n`, wait 2 s, `a`. The FC side is read over USB with `msp_check.py rc` where the row says so.

Since 2026-12-02 #236 is set up on the drone, so the "stick on the FC" part of D1 and D2 can be checked: SD on AUX4, mask 8 (yaw only). SD's pilot position is the one with the radio's LED **on**; ground control is LED **off**. SD goes to ground control only once `ground_link.py` shows `STREAMING` (#236), and `override=ON` in its status lines confirms it.

| # | Fault | Command | Expected safe state | Time measured from → to | Ready? |
|---|---|---|---|---|---|
| D1 | Wi-Fi off (link loss) | Yaw trim off centre (the FC reads about 1550 with SD at pilot); `n`, `a`, wait for `STREAMING`, **only then** SD to ground control; `s`; leave SD at ground control 5 s | ESP link failsafe | last SETPOINT → `LINK_FAILSAFE_ENTERED` (printed by `ground_link.py`; 254 ms on 2026-11-27, 258–274 ms on 2026-12-04) | ✅ Dry run on 2026-12-04 (§6), ESP and FC side: `LINK_FAILSAFE_ENTERED` 258–274 ms, then the radio's yaw back on the FC with SD still at ground control. For the FC side, keep the yaw trim off centre and read the FC's yaw as in D2 |
| D2 | Kill the ground app | Yaw trim off centre (the FC reads about 1550 with SD at pilot); `n`, `a`, wait for `STREAMING`, **only then** SD to ground control. `p` (the sim-to-real sequence, #244), then `k` (sockets closed, no BYE) during the yaw +1000 step, 17.0–18.0 s after `p`. To see it: `msp_check.py --usb rc --rate 50 --log <reads>.csv` in one terminal and `tail -f <reads>.csv \| cut -d, -f4` (the FC's yaw) in another; press `k` while it shows 2000 | ESP link failsafe: stick back to neutral, RC stops about 1 s after `LINK_FAILSAFE`, then the FC takes the radio's yaw, with SD still at ground control | `k` → stick back to neutral, read on the FC with `msp_check.py --usb rc` (write its poll period in the result: it limits the timing). Pass is the sequence above, not an exact ms value | ✅ Dry run on 2026-12-04 (§6): the whole sequence, with the yaw trim off centre through the kill. Partial on 2026-12-02 (trim centred, so the radio's yaw and the ESP's neutral both read 1500). Keep the trim off centre at the rehearsal, or the last step can't be seen |
| D3 | Kill `flight_interface` | `make real`, then `docker kill ground-flight_interface` | ESP link failsafe (no BYE, A6) | kill → failsafe | Needs `make real` on the drone and `env/real.env` |
| D4 | ESP reset | none on the drone | ESP back in `NO_SESSION`; no ground value without a new HELLO and ARM | n/a | **HIL only, see H7** (ThiagoTEP on #258, 2026-11-30): no ESP-only reset is usable on the drone. Its USB (the RTS line H7 pulses) stays unplugged while it is wired to the FC (ADR-012, Safety Rules #9), the gateway has no reset command, OTA runs only with no session, and pressing a button would mean touching the drone while it streams (Safety Rules #18). The firmware is the same as on the HIL bench |
| D5 | Bad MAC | `g` (bad tag) | Frame refused, `rx_rejected` goes up, still `STREAMING` | n/a | ✅ Dry run on 2026-12-04 (§6) |
| D6 | Replayed packet | `g` (duplicate and old seq), `h` (replayed HELLO) | Frame refused; the replayed HELLO gets no confirmed session (the ESP answers it with a pending session it drops after 2 s, as the replay can't prove it has the key) | n/a | ✅ Dry run on 2026-12-04 (§6) |
| D7 | Out-of-range values | none on the drone | Value clamped at the ESP | n/a | **Covered by H5 (HIL), not repeated on the drone.** The clamp is the shared protocol library (`drone/lib/protocol/src/setpoint.cpp`), the same code on the bench and on the drone, and H5, the C++ tests and the golden vectors check it. No out-of-range flag in `ground_link.py` (Dot99, BrunoBMFT on #258, 2026-11-30) |
| D8 | ELRS TX off | #257 (three cases, safety pilot) | Betaflight RX failsafe | TX off → failsafe flag in `MSP_STATUS` | Needs #257 |

## 6. Results

Filled in at the rehearsal (#259) and the live demo (#245): one line per row above.

| # | Date | Config | Expected safe state | Seen | Time to safe state | Pass |
|---|---|---|---|---|---|---|
| D2 (dry run) | 2026-12-02 | Drone props off, FC disarmed (SA off), mask 8, FC `serial_update_rate_hz` 100, ESP `sd-gw 0.2.0`; `msp_check.py --usb rc --rate 50` (reads about every 22 ms, largest gap 40 ms around the kill) | ESP link failsafe: stick back to neutral, RC stops about 1 s after `LINK_FAILSAFE` | The FC's yaw read 2000 (the ground's yaw +1000) until 168 ms after `k`, then 1500 (the ESP's `T_fresh` neutral) from 188 ms on, and stayed 1500 for the 17 s read after the kill. Three more tries the same day (below) gave 182–206 ms from `k` and did not show more. Not shown: `LINK_FAILSAFE_ENTERED` (`k` ends `ground_link.py`, which prints it), and whether RC stopped and the radio took yaw back (the ESP's neutral and a centred yaw stick both read about 1500) | `k` → neutral: **188 ms** (−20/+0 ms: the read before was 168 ms) | Partial |
| D5, D6 (dry run) | 2026-12-04 | Drone props off, FC disarmed (SA off), mask 8, FC `serial_update_rate_hz` 100 (`diff_all_2026-12-04_102207.txt`), ESP `sd-gw 0.2.0` | Frame refused; the replayed HELLO gets no confirmed session (a pending session is dropped after 2 s); still `STREAMING` | `g`: `rx_rejected` 0 → 5 (one per bad frame), still `STREAMING`. `h`: the replay got a HELLO_ACK for a pending session it can't confirm (no key), and the ESP closed that connection 2 s later; the real session stayed `STREAMING`. The run ended with `s`: `LINK_FAILSAFE_ENTERED` 258 ms after the last SETPOINT (D1, ESP side) (`results/d56_2026-12-04.log`) | n/a (`s`: 258 ms) | ✅ |
| D2 (dry run) | 2026-12-04 | Drone props off, FC disarmed (SA off), mask 8, FC `serial_update_rate_hz` 100 (`diff_all_2026-12-04_102207.txt`), ESP `sd-gw 0.2.0`; yaw trim off centre (the radio's yaw read 1658); `msp_check.py --usb rc --rate 50` (reads every 20 ms, largest gap 53 ms) | ESP link failsafe: stick back to neutral, RC stops about 1 s after `LINK_FAILSAFE`, then the radio's yaw | The FC's yaw read 2000 until 174 ms after `k`, 1500 (the ESP's neutral) from 194 ms, then **1658, the radio's yaw, from 1.57 s, with SD still at ground control** (the read before, at 1.53 s, was 1500). `k` was 8 ms after the last SETPOINT sent (`results/d2e_*`, `d12_reads_2026-12-04.csv`) | `k` → neutral **194 ms** (−20/+0 ms); `k` → radio's yaw **1.57 s** (−40/+0 ms) | ✅ |
| D1 (dry run) | 2026-12-04 | Drone props off, FC disarmed (SA off), mask 8, FC `serial_update_rate_hz` 100 (`diff_all_2026-12-04_102207.txt`), ESP `sd-gw 0.2.0`; yaw trim off centre (1553); same `msp_check.py` read (largest gap 43 ms) | ESP link failsafe, then the radio's yaw | `s`: `LINK_FAILSAFE_ENTERED` 274 ms after the last SETPOINT. The FC's yaw went 1553 (SD at pilot) → 1500 (SD to ground control, the ESP's neutral) → **1555, the radio's yaw, with SD still at ground control**, and stayed there until SD went back to pilot (`results/d1b_*`). A first try the same day (`results/d1_*`, 264 ms) had the trim back at centre, so its FC side showed nothing | last SETPOINT → `LINK_FAILSAFE_ENTERED` **274 ms**; `s` → radio's yaw about 1.6–2.1 s (matched through the SD flip: the two logs share no clock event) | ✅ |
| D5 (rehearsal #259) | 2026-12-04 | Drone props off, FC disarmed (SA off), safety pilot BrunoBMFT, mask 8 (`ground_link.py --mask 8`), FC `serial_update_rate_hz` 500 (`diff_all_2026-12-04_115330.txt`), ESP `sd-gw 0.2.0` | Frame refused, still `STREAMING` | `g`: `rx_rejected` 0 → 5 (bad tag, duplicate seq, old seq, bad mode, random bytes), still `STREAMING` (`results/r259_d56_2026-12-04.log`) | n/a | ✅ |
| D6 (rehearsal #259) | 2026-12-04 | Drone props off, FC disarmed (SA off), safety pilot BrunoBMFT, mask 8 (`ground_link.py --mask 8`), FC `serial_update_rate_hz` 500 (`diff_all_2026-12-04_115330.txt`), ESP `sd-gw 0.2.0` | Frame refused; the replayed HELLO gets no confirmed session | `h`, in the same session as D5: the replay got a HELLO_ACK for a pending session, which the ESP closed 2.0 s later; the real session stayed `STREAMING` (`results/r259_d56_2026-12-04.log`) | n/a | ✅ |
| D2 (rehearsal #259) | 2026-12-04 | Drone props off, FC disarmed (SA off), safety pilot BrunoBMFT, mask 8 (`ground_link.py --mask 8`), FC `serial_update_rate_hz` 500 (`diff_all_2026-12-04_115330.txt`), ESP `sd-gw 0.2.0`; yaw trim off centre (the radio's yaw read 1555–1558 with SD at pilot before the run); `msp_check.py --usb rc --rate 50` | ESP link failsafe, RC stops, then the radio's yaw with SD still at ground control | `k` during the sequence's level step, when the FC already read 1500, so the step to neutral can't be seen. Then **1555, the radio's yaw, with SD still at ground control**, 1.56 s after `k`: the radio's yaw can only come back once the ESP has stopped RC (1 s after `LINK_FAILSAFE`, about 1.25 s after its last SETPOINT, `fc_output()`), so the failsafe and the RC stop happened; the dry run's 1.57 s shows the same timing with the neutral step seen (194 ms) (`results/r259_d2_2026-12-04.log`, `r259_d2_sends_2026-12-04_125353.csv`, `r259_reads_2026-12-04.csv`) | `k` → radio's yaw **1.56 s**; `k` → neutral not seen (yaw already 1500) | ✅ (failsafe and RC stop shown by the radio's yaw at 1.56 s; neutral step from the dry run) |
| D1 (rehearsal #259) | 2026-12-04 | Drone props off, FC disarmed (SA off), safety pilot BrunoBMFT, mask 8 (`ground_link.py --mask 8`), FC `serial_update_rate_hz` 500 (`diff_all_2026-12-04_115330.txt`), ESP `sd-gw 0.2.0`; yaw trim re-centred after D2, then set off centre again (the radio's yaw read 1547–1557 with SD at pilot just before the run); same `msp_check.py` read | ESP link failsafe, then the radio's yaw with SD still at ground control | `s`: `LINK_FAILSAFE_ENTERED` 253 ms after the last SETPOINT; the FC's yaw went 1500 (SD at ground control) → **1525, the radio's yaw, with SD still at ground control**, then rose to 1552 over the next 15 s: the trim was moved while SD was at ground control, so 1525 is the trim at that moment, not a different radio value (`results/r259_d1_2026-12-04.log`) | last SETPOINT → `LINK_FAILSAFE_ENTERED` **253 ms**; `s` → radio's yaw about 1.7–2.2 s (matched through the SD flip) | ✅ |
| S2 (rehearsal #259) | 2026-12-07 | PX4 v1.17.0 SITL (`gz_x500`), `make sim` on a laptop, `dev` at 00a2715; `flight_interface` px4 backend, 50 Hz, neutral after 0.25 s, mask 15; hovering at about 1.7 m in Offboard, controller holding zero velocity | `flight_interface` neutral after 250 ms; PX4 position hold | One `setpoint stale: last one 0.24 s ago (timeout 0.25 s), neutral`; after `$C start mission controller`, one `setpoint fresh again`. `date -u` → warning 0.37 s (the cross-check) | kill → neutral **0.24 s** (the last setpoint's age) | ✅ |
| S3a (rehearsal #259) | 2026-12-07 | PX4 v1.17.0 SITL (`gz_x500`), `make sim` on a laptop, `dev` at 00a2715; `flight_interface` px4 backend, 50 Hz, neutral after 0.25 s, mask 15; hovering at about 1.7 m in Offboard, controller holding zero velocity | Clamped to 15°, `attitude setpoint clamped: roll` | The clamp warning once; in the ULog PX4's roll setpoint peaked at **15.0°** and its roll at 14.6° while the 90° messages arrived | n/a | ✅ |
| S3b (rehearsal #259) | 2026-12-07 | PX4 v1.17.0 SITL (`gz_x500`), `make sim` on a laptop, `dev` at 00a2715; `flight_interface` px4 backend, 50 Hz, neutral after 0.25 s, mask 15; hovering at about 1.7 m in Offboard, controller holding zero velocity | Dropped, warning logged, nothing reaches PX4 | One `Ignored a bad attitude setpoint` (throttled to once per 2 s); no `setpoint fresh again` during S3b, so no message was accepted | n/a | ✅ |
| S1 (rehearsal #259) | 2026-12-07 | PX4 v1.17.0 SITL (`gz_x500`), `make sim` on a laptop, `dev` at 00a2715; `flight_interface` px4 backend, 50 Hz, neutral after 0.25 s, mask 15; hovering at about 1.7 m in Offboard, controller holding zero velocity; `COM_OF_LOSS_T` 1.0, `COM_FAIL_ACT_T` 5.0, `COM_OBL_RC_ACT` 0, `NAV_RCL_ACT` 2 | Offboard lost after 1 s → Return (no Hold, §3 S1) | Last `offboard_control_mode` at 184.864 s (PX4 boot time), `offboard_control_signal_lost` at 185.908 s, `nav_state` Offboard → Auto RTL at 185.92 s; Return climbed to 5 m, flew home, landed (196.66 s) and disarmed (198.664 s) | last Offboard message → Offboard lost **1.04 s**, → Return **1.06 s**; Return → disarmed 12.7 s | ✅ |

Rehearsal (#259, 2026-12-04, 12:50–12:55, FC at 500 Hz): the drone part (D5, D6, D2, D1) passed, with the same pass results as the dry runs. The FC ran at 500 Hz instead of the dry runs' 100 Hz, and D1's `LINK_FAILSAFE_ENTERED` came at 253 ms instead of 274 ms: both are the 250 ms `T_loss` plus a few ms (253–274 ms across all drone runs). The one difference is D2's step to neutral, which the dry run measured (194 ms) but the rehearsal could not see (the FC already read 1500 at `k`). Video (team and facilitators only): [drone part](https://drive.google.com/file/d/1aQq_URy2SdlmMFFmVFOLybKIDA8hWe2g/view?usp=drive_link). SITL part (S1–S3) on 2026-12-07 by ThiagoTEP (logs on #259, no video): all pass; S1 went to Return with no Hold, which matches PX4 v1.17.0's source (§3 S1). The HIL part (H1–H7) follows on #259. Not run: D3 (needs `make real` and `env/real.env`), D4 (HIL only, H7), D7 (covered by H5), D8 (needs #257).

Dry-run notes (2026-12-02): The ESP sends neutral from `T_fresh` (150 ms after its last accepted SETPOINT), enters `LINK_FAILSAFE` at 250 ms, keeps neutral for 1 s, then stops sending RC (`drone/lib/protocol/src/link.cpp`, `fc_output()`); only then can the radio's yaw come back. After the kill the FC's yaw read exactly 1500 for 17 s while the radio's centred roll and pitch read 1505–1510, so the FC may keep the ESP's last value once RC stops, rather than take the radio's: to be checked with the yaw off centre. **Checked on 2026-12-04:** it takes the radio's (the D2 and D1 rows above, dry runs and rehearsal).

Further tries on 2026-12-02 (logs `results/d2b_*`, `d2c_*`, `d2d_*`): `k` → neutral was 182–206 ms each time (from `k`, as D2 defines it). None showed the radio taking yaw back by itself: the radio's centred yaw reads exactly 1500, the same as the ESP's neutral, and the off-centre value (stick to 1701, then the trim to about 1570) was no longer there at the kill. In the last try the pilot flipped SD to the pilot position (LED on) 7.6 s after the kill and moved the yaw stick: the FC followed it at once, so the SD takeover works after a ground kill. Whether the FC also returns yaw to the radio **with SD still at ground control**, once the ESP stops sending (about 1.25 s after the kill), was open on 2026-12-02; **answered on 2026-12-04: it does** (next paragraph).

Dry-run notes (2026-12-04): the trim was off centre through the kill, as planned after 2026-12-02. **The open question is answered:** once the ESP stops sending RC (about 1.25 s after its last accepted SETPOINT, `fc_output()`), Betaflight gives yaw back to the radio by itself, with SD still at ground control; no SD flip is needed. The FC showed the radio's yaw 1.57 s after `k` in D2, about 0.3 s after the ESP's 1.25 s; where that extra time goes (the ESP's last frames, Betaflight's MSP override timeout) was not measured. D1 ends the same way: after `LINK_FAILSAFE` it runs the same ESP code as D2. On 2026-12-02 the radio was centred, so the radio's yaw and the ESP's neutral both read 1500 and could not be told apart. In the D2 run SD was again at ground control before `STREAMING` (`override=ON` already in `SESSION_IDLE`); in D1 the order was right. At the rehearsal: SD to ground control only after `STREAMING`, and the trim off centre for D1 and D2. A 500 Hz `serial_update_rate_hz` test (#252) ran the same morning; the FC was back at 100 before these rows ran.

## 7. Related pages

[[Testing Strategy]] · [[ESP_to_FC]] · [[Safety Rules]] · [[ADR-004 ESP Failsafe|ADR-004]] · [[ADR-025 flight_interface Ground Node|ADR-025]] · [[PX4 SITL Setup]] · [[HIL Overview]]

## 8. Glossary

| Term | Meaning |
| --- | --- |
| **E-stop** | Emergency stop: every path that takes control away from the ground and brings the drone to a defined safe state. |
| **Fault injection** | Causing a fault on purpose (kill a process, cut the link, send bad data) to check the system reaches its safe state. |
| **Safe state** | The state the system must end in after a fault, written down before the test. |
| **Time to safe state** | Time from the fault to the safe state, measured per run (REQ-SAF-021). |
| **`T_fresh` / `T_loss`** | 150 ms without a SETPOINT: neutral sticks; 250 ms: `LINK_FAILSAFE` ([[ADR-004 ESP Failsafe\|ADR-004]]). |
| **HIL** | Hardware-in-the-loop: the spare ESP on the Pi, with the Pi playing the FC and the ground. |
| **SITL** | Software-in-the-loop: the flight stack (PX4 or Betaflight) running on a PC. |
| **Offboard-loss failsafe** | PX4's own action when the offboard setpoint stream stops. |
| **RX failsafe** | Betaflight's action when the radio link is lost (stage 1 hold, stage 2 `DROP`). |
| **`rx_rejected`** | The ESP's count of frames it refused, sent to the ground in STATE. |
