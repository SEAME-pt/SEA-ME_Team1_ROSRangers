---
title: E-stop Fault Runbook
type: test-plan
status: draft
date: 2026-11-30
updated: 2026-12-02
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
| S1 | Kill `flight_interface` | `$C kill -s SIGKILL flight_interface_sim` (no restart, A6) | PX4 Offboard-loss failsafe: Offboard lost after `COM_OF_LOSS_T` (1 s) → Hold for `COM_FAIL_ACT_T` (5 s) → Return (`NAV_RCL_ACT` 2: climb, fly home, land). `COM_OBL_RC_ACT` 0 (Position) can't run without RC in the sim (PX4 v1.17.0 defaults, BrunoBMFT on #258, 2026-11-30) | Two times from the PX4 log: kill → Hold, then Hold → Return | Needs #199 ✅ (PR #253 merged); dry run. The fallback to Return is worked out from the defaults, not measured yet |
| S2 | Kill the ground app | `date -u +%T.%3N; $C kill -s SIGKILL mission controller` (the time printed is a cross-check, see the time column) | Ground neutral: `flight_interface` sees no setpoint for `MAX_TARGET_TIMEOUT` (250 ms) and sends neutral; with the px4 backend neutral is PX4's position hold (F19) | kill → the `setpoint stale` warning in `$C logs -t flight_interface_sim` (UTC). The kill time is the warning's time minus the age it gives for the last setpoint (the last setpoint arrived just before the kill). Accurate to about 20–40 ms: the last setpoint can come up to one controller period (20 ms) before the kill, and the warning comes on a 20 ms tick. The `date -u` time is only a cross-check: it is printed before `docker compose` starts, about 0.25–0.3 s before the kill lands | ✅ Dry run on 2026-12-03 (#266 branch, 2 runs): one stale warning, last setpoint 0.25 s old, so kill → neutral 0.25 s; `date -u` → warning 0.56 s and 0.51 s. After `$C start mission controller`, one `setpoint fresh again` |
| S3 | Out-of-range values | §3.1: stop the controller, then publish roll 90° (S3a) and throttle 1.5 (S3b) on `/control/attitude_setpoint` for 2 s | S3a: value clamped, roll 15° (`TILT_CAP_DEG`, F4, F18; mask 15 owns roll in the sim), `flight_interface` logs "attitude setpoint clamped: roll". S3b: the message is dropped as malformed (throttle outside 0–1, F18) and the warning is logged; nothing reaches PX4, and position hold continues (the link has been neutral since S3a ended, so there is no new neutral to time) | n/a (pass/fail, from the `flight_interface` log and PX4's attitude) | Dry run |

### 3.1 S3 commands

`flight_interface_sim` reads `/control/attitude_setpoint` (`std_msgs/String`, JSON with `roll`, `pitch`, `yaw_rate` in degrees, `throttle` 0–1 and `active`; `guard.py` `parse_setpoint()`). The controller publishes on it at 50 Hz, so stop it first, or its next message replaces the hand-written one within 20 ms:

```bash
cd drone/ground
C="docker compose --env-file env/sim.env --profile sim"
$C stop controller
# S3a: roll 90 deg, 2 s at 50 Hz -> clamped to 15 deg
$C run --rm echo ros2 topic pub -r 50 -t 100 /control/attitude_setpoint std_msgs/msg/String \
  "data: '{\"roll\": 90.0, \"pitch\": 0.0, \"yaw_rate\": 0.0, \"throttle\": 0.73, \"active\": true}'"
# S3b: throttle 1.5 -> dropped as malformed, then neutral
$C run --rm echo ros2 topic pub -r 50 -t 100 /control/attitude_setpoint std_msgs/msg/String \
  "data: '{\"roll\": 0.0, \"pitch\": 0.0, \"yaw_rate\": 0.0, \"throttle\": 1.5, \"active\": true}'"
$C start controller
```

`0.73` is the sim's `hover_throttle` (`config/sim.yaml`). Watch the `flight_interface_sim` log (`$C logs -f flight_interface_sim`) for the clamp warning and the dropped messages. The malformed-message warning is throttled to once every 2 s, so S3b shows one or two lines, not one per message.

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
| H7 | ESP reset | `test_esp_reset_mid_session_needs_a_new_hello_and_arm` (own SoftAP window in `hil.yaml`, `-k esp_reset`) | After the reboot the ESP is in `NO_SESSION`: the old session's ground values never reach the FC, a new session starts in `SESSION_IDLE` and needs an operator ARM; only neutral RC on the UART | reset → new HELLO_ACK (printed by the test with `-rP`; it includes the test's own 1 s of old-session sending first) | ✅ In CI on `dev` since 2026-11-30 (#262, with the reboot proof: boot release, no BYE "replaced"). 4 of 4 green: 3 branch runs, then `dev` run 46408613832; reset → new HELLO_ACK 2.0–2.2 s |

## 5. Drone, props off (`ground_link.py`)

Drone on the bench, props off, battery in, safety pilot with the radio. `python3 drone/tools/bench/ground_link.py | tee results/estop_<date>.log`, `n`, wait 2 s, `a`. The FC side is read over USB with `msp_check.py rc` where the row says so.

Since 2026-12-02 #236 is set up on the drone, so the "stick on the FC" part of D1 and D2 can be checked: SD on AUX4, mask 8 (yaw only). SD's pilot position is the one with the radio's LED **on**; ground control is LED **off**. SD goes to ground control only once `ground_link.py` shows `STREAMING` (#236), and `override=ON` in its status lines confirms it.

| # | Fault | Command | Expected safe state | Time measured from → to | Ready? |
|---|---|---|---|---|---|
| D1 | Wi-Fi off (link loss) | `s` | ESP link failsafe | last SETPOINT → `LINK_FAILSAFE_ENTERED` (printed by `ground_link.py`; 254 ms on 2026-11-27) | ✅ (ESP side). FC side: possible since #236 (2026-12-02), read the FC's yaw with `msp_check.py --usb rc` as in D2; not run yet |
| D2 | Kill the ground app | `p` (the sim-to-real sequence, #244), then `k` (sockets closed, no BYE) during the yaw +1000 step, 17.0–18.0 s after `p`. To see it: `msp_check.py --usb rc --rate 50 --log <reads>.csv` in one terminal and `tail -f <reads>.csv \| cut -d, -f4` (the FC's yaw) in another; press `k` while it shows 2000 | ESP link failsafe: stick back to neutral, RC stops about 1 s after `LINK_FAILSAFE` | `k` → stick back to neutral, read on the FC with `msp_check.py --usb rc` (write its poll period in the result: it limits the timing). Pass is the sequence above, not an exact ms value | Dry run (Dot99, BrunoBMFT on #258, 2026-11-30). **Partial on 2026-12-02** (§6): the `T_fresh` neutral is shown, the link failsafe and the radio taking yaw back are not. To show them: the yaw trim off centre **through the kill**, SD left at ground control until the FC's yaw shows the trim value (§6 notes) |
| D3 | Kill `flight_interface` | `make real`, then `docker kill ground-flight_interface` | ESP link failsafe (no BYE, A6) | kill → failsafe | Needs `make real` on the drone and `env/real.env` |
| D4 | ESP reset | none on the drone | ESP back in `NO_SESSION`; no ground value without a new HELLO and ARM | n/a | **HIL only, see H7** (ThiagoTEP on #258, 2026-11-30): no ESP-only reset is usable on the drone. Its USB (the RTS line H7 pulses) stays unplugged while it is wired to the FC (ADR-012, Safety Rules #9), the gateway has no reset command, OTA runs only with no session, and pressing a button would mean touching the drone while it streams (Safety Rules #18). The firmware is the same as on the HIL bench |
| D5 | Bad MAC | `g` (bad tag) | Frame refused, `rx_rejected` goes up, still `STREAMING` | n/a | ✅ |
| D6 | Replayed packet | `g` (duplicate and old seq), `h` (replayed HELLO) | Frame refused; the replayed HELLO gets no session | n/a | ✅ |
| D7 | Out-of-range values | none on the drone | Value clamped at the ESP | n/a | **Covered by H5 (HIL), not repeated on the drone.** The clamp is the shared protocol library (`drone/lib/protocol/src/setpoint.cpp`), the same code on the bench and on the drone, and H5, the C++ tests and the golden vectors check it. No out-of-range flag in `ground_link.py` (Dot99, BrunoBMFT on #258, 2026-11-30) |
| D8 | ELRS TX off | #257 (three cases, safety pilot) | Betaflight RX failsafe | TX off → failsafe flag in `MSP_STATUS` | Needs #257 |

## 6. Results

Filled in at the rehearsal (#259) and the live demo (#245): one line per row above.

| # | Date | Config | Expected safe state | Seen | Time to safe state | Pass |
|---|---|---|---|---|---|---|
| D2 (dry run) | 2026-12-02 | Drone props off, FC disarmed (SA off), mask 8, FC `serial_update_rate_hz` 100, ESP `sd-gw 0.2.0`; `msp_check.py --usb rc --rate 50` (reads about every 22 ms, largest gap 40 ms around the kill) | ESP link failsafe: stick back to neutral, RC stops about 1 s after `LINK_FAILSAFE` | The FC's yaw read 2000 (the ground's yaw +1000) until 168 ms after `k`, then 1500 (the ESP's `T_fresh` neutral) from 188 ms on, and stayed 1500 for the 17 s read after the kill. Three more tries the same day (below) gave 182–206 ms from `k` and did not show more. Not shown: `LINK_FAILSAFE_ENTERED` (`k` ends `ground_link.py`, which prints it), and whether RC stopped and the radio took yaw back (the ESP's neutral and a centred yaw stick both read about 1500) | `k` → neutral: **188 ms** (−20/+0 ms: the read before was 168 ms) | Partial |

Dry-run notes (2026-12-02): The ESP sends neutral from `T_fresh` (150 ms after its last accepted SETPOINT), enters `LINK_FAILSAFE` at 250 ms, keeps neutral for 1 s, then stops sending RC (`drone/lib/protocol/src/link.cpp`, `fc_output()`); only then can the radio's yaw come back. After the kill the FC's yaw read exactly 1500 for 17 s while the radio's centred roll and pitch read 1505–1510, so the FC may keep the ESP's last value once RC stops, rather than take the radio's: to be checked with the yaw off centre.

Further tries on 2026-12-02 (logs `results/d2b_*`, `d2c_*`, `d2d_*`): `k` → neutral was 182–206 ms each time (from `k`, as D2 defines it). None showed the radio taking yaw back by itself: the radio's centred yaw reads exactly 1500, the same as the ESP's neutral, and the off-centre value (stick to 1701, then the trim to about 1570) was no longer there at the kill. In the last try the pilot flipped SD to the pilot position (LED on) 7.6 s after the kill and moved the yaw stick: the FC followed it at once, so the SD takeover works after a ground kill. Whether the FC also returns yaw to the radio **with SD still at ground control**, once the ESP stops sending (about 1.25 s after the kill), is still open.

For the next try (before or at the rehearsal, #259): (1) SD at the pilot position, the yaw trim off centre until the FC's yaw reads about 1550 with hands off, and **leave it there**; (2) `n`, `a`, `STREAMING`, then SD to ground control (the FC's yaw reads 1500); (3) `p`, `k` at 2000; (4) **leave SD at ground control** and watch the FC's yaw for 5 s: back to about 1550 means RC stopped and the radio has yaw (pass); 1500 is also a pass, see below; (5) SD to the pilot position, the trim back to centre. SD was in the ground-control position before `STREAMING` (`override=ON` in the status lines before the ARM). Nothing reached the FC early (with no ground values Betaflight uses the radio's), but the order for the rehearsal is SD only after `STREAMING`. The first try pressed `k` 12.9 s after `p`, in the pitch −1000 step, where the FC's yaw was already 1500: hence the `tail -f` view in D2's row. D1, D5 and D6 were not run on 2026-12-02.

**What a 1500 in step (4) means:** 1500 is the neutral yaw (no turn), the last value the ESP sent before it stopped. The FC keeps it: yaw stays at neutral, not at the radio's trim value, until the pilot flips SD to the pilot position (shown on 2026-12-02: the FC follows the stick at once) or disarms with SA. It is **not a fail**: the safe state of D2 is neutral sticks, and nothing moves without the pilot. It is recorded as a finding, not an Incident (nothing faulted): it differs from D2's expected "RC stops, the radio has the stick back", so it goes to [[Open Questions]] and #236, and D2's expected state is updated once the team decides (a dated [[ADR-010 MSP Override|ADR-010]] entry, since it is about who has the sticks under MSP Override). At the rehearsal, record it as "neutral held until SD" and go on.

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
