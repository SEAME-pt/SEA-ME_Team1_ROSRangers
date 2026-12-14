---
title: Protocol Spec v0 (Ground ↔ ESP)
type: interface-spec
status: accepted
version: 1.7
date: 2026-10-12
updated: 2026-12-10
project: SEA autonomous drone
aliases:
  - Communication Message Specification
tags:
  - architecture
  - protocol
  - communication
---

# Protocol Spec v0 (Ground ↔ ESP)

> [!success] Status: ACCEPTED v1.7 (v1.7: `FC_TELEMETRY`, the `HOLD` flag and the hold failsafe, #236, draft until reviewed; v1.6.3: the late bound confirmed, #219; v1.6: `override_active` values, #176; v1.5: the late check, #204). v1.0 was frozen at the design review of 2026-11-03 (Guilherme, Bruno, Paulo; GitHub #97). Changes from now on go through a dated entry in §8 or an ADR. The items left open by the review were decided on 2026-11-05 (GitHub #142, §7.5); one key per direction was added the same day (#150, §1). The counter reporting left open in §7.5 was decided on 2026-11-16 (#149).
> Implements [[ADR-001 Message Categories|ADR-001]], [[ADR-002 Message Integrity|ADR-002]], [[ADR-003 Sequence Acceptance|ADR-003]], [[ADR-005 TCP Session|ADR-005]] and [[ADR-008 Telemetry Transport|ADR-008]]. This is the "Communication Message Specification" suggested in [[PC_to_ESP]] (OD-02, OD-03, OD-08, OD-19). All integers are little-endian.

---

## 1. Header (20 bytes) + payload + tag (8 bytes)

| Off | Size | Field | Notes |
|---|---|---|---|
| 0 | 2 | magic | `0x53 0x44` ("SD"), fast reject |
| 2 | 1 | version | `1` |
| 3 | 1 | type | ranges in §2 |
| 4 | 1 | flags | reserved in v0: sent as 0, ignored (§7.5) |
| 5 | 1 | reserved | 0 |
| 6 | 2 | payload_len | ≤ 256. Also the **TCP framing** length (OD-03) |
| 8 | 4 | session_id | 0 only in `HELLO`. `HELLO_ACK` carries the new `session_id` in the header and in the payload |
| 12 | 4 | seq | per sender, per session, **per transport** (TCP and UDP each count on their own), starts at 1. `HELLO` and `HELLO_ACK` use 1 |
| 16 | 4 | t_send_us | sender monotonic µs (u32, wraps every 71.6 min). The ground uses **`CLOCK_MONOTONIC_RAW`**, which NTP/chrony cannot slew (2026-11-16, #204). Freshness still uses the ESP's receive clock; since v1.5 the ESP also uses `t_send_us` for the late check (§4 rule 3a). |
| 20 | n | payload | |
| 20+n | 8 | tag | HMAC-SHA256(key of this direction, bytes 0..20+n-1), first 8 bytes |

The library defines the sizes and the magic as constants in `frame.hpp`:

```cpp
// excerpt: frame constants
constexpr std::uint8_t kMagic0 = 0x53; // 'S'
constexpr std::uint8_t kMagic1 = 0x44; // 'D'
constexpr std::uint8_t kWireVersion = 1;
constexpr std::size_t kHeaderSize = 20;
constexpr std::size_t kTagSize = 8;
constexpr std::size_t kMaxPayload = 256;
constexpr std::size_t kMaxFrame = kHeaderSize + kMaxPayload + kTagSize;
```
Source: [`drone/lib/protocol/include/sd/frame.hpp` L11–17](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/lib/protocol/include/sd/frame.hpp#L11-L17) @ `ce9e919`

Session key ([[ADR-002 Message Integrity|ADR-002]]): `session key = HMAC-SHA256(PSK, "sess" || ground_nonce || esp_nonce)`. `HELLO` and `HELLO_ACK` are tagged with the PSK (the session key needs `esp_nonce`, which is inside `HELLO_ACK`). Before a session, the ESP accepts only `HELLO` and the ground only `HELLO_ACK`: any other type checked with the PSK is dropped (`reject:wrong_direction`), so a reflected `HELLO` or `HELLO_ACK` does nothing. A `HELLO` must have `session_id` 0; a `HELLO_ACK` must carry the same non-zero `session_id` in its header and payload (`reject:wrong_session` otherwise). Both use seq 1 (`reject:bad_seq` otherwise). Payload sizes are checked as in §3. Checked in this order: tag (with the PSK), type, payload size, `session_id`, seq. `HELLO` and `HELLO_ACK` are TCP types (§2): only frames from the TCP connection go to this check.

Random values: `ground_nonce` comes from the ground's operating-system random source, `esp_nonce` and `session_id` from the ESP8266 hardware random number generator (#101/#102). They must never repeat: a repeated pair of nonces gives the same keys, and a recorded session could then be replayed whole. Every `HELLO` (type 0x01) goes to this check, also during a session: a new `HELLO` opens a pending session, which replaces the current one only once its first valid frame arrives (§3.1, `BYE` reason 3, #156), and the in-session receiver never accepts it.

Every later message is tagged with the key of its direction (2026-11-05, #150): `ground→ESP key = HMAC-SHA256(session key, "g2e")` and `ESP→ground key = HMAC-SHA256(session key, "e2g")`. Each side seals with its sending key and checks with its receiving key, so a frame sent back to its own sender fails the tag (`reject:bad_tag`). The session key itself tags nothing and is wiped once both keys are derived.

## 2. Type ranges (five categories)

| Range | Category | Transport |
|---|---|---|
| 0x01–0x1F | Session / command | TCP |
| 0x20–0x3F | Configuration | TCP |
| 0x40–0x5F | Diagnostics (logs, events) | TCP |
| 0x60–0x7F | Control setpoints | UDP |
| 0x80–0x9F | Telemetry (periodic state) | UDP |

A type that arrives on the other transport is rejected as `reject:wrong_transport`, with its own counter, counted in `rx_rejected`, after the type check and before rule 3. Both transports use the same direction keys and count `seq` apart, so without this check a frame captured on one transport could be replayed on the other (added 2026-11-05, #99).

Each side also accepts only the types the **other** side sends (2026-11-05, #152): the ESP receives `SETPOINT`, `ARM_CONTROL_REQUEST`, `RESUME_REQUEST`, `BYE`, `CONFIG_GET` and `CONFIG_SET`; the ground receives `STATE`, `FC_HEALTH` (v1.4), `FC_TELEMETRY` (v1.7), `ARM_CONTROL_ACK`, `RESUME_ACK`, `BYE`, `CONFIG_ACK` and `EVENT`. Any other type is `reject:wrong_direction`, with its own counter, counted in `rx_rejected`, after the transport check. The direction keys (§1) already refuse a node's own frames; this check still does if both ends got the keys wrong, except for `BYE`, which both sides send: a reflected `BYE` can then end the session (never inject control). The direction keys stop it.

## 3. Messages v0

| Type | Name | Bytes | Payload |
|---|---|---|---|
| 0x01 | HELLO | 17 | proto u8, ground_nonce[16] (tag uses the PSK) |
| 0x02 | HELLO_ACK | 32 | session_id u32, esp_nonce[16], fw_version[12] (tag uses the PSK) |
| 0x03 | ARM_CONTROL_REQUEST | 1 | mask u8 (expected override mask) |
| 0x04 | ARM_CONTROL_ACK | 1 | result u8 (§3.1) |
| 0x05 | RESUME_REQUEST | 0 | none |
| 0x06 | RESUME_ACK | 1 | result u8 (§3.1) |
| 0x07 | BYE | 1 | reason u8 (§3.1) |
| 0x20 / 0x21 | CONFIG_GET / CONFIG_SET | 5 | key u8, value i32 (ignored in `CONFIG_GET`, sent as 0). Keys in §7.3. `CONFIG_SET` is rejected while control is enabled (OD-16) |
| 0x22 | CONFIG_ACK | 6 | key u8, result u8 (§3.1), value i32 (the current value; after a refused `CONFIG_SET`, the unchanged one; 0 when there is no value, for example an unknown key). Reply to `CONFIG_GET` and `CONFIG_SET` |
| 0x40 | EVENT | 2–66 | code u16 (§3.1), text[≤64] |
| 0x60 | SETPOINT | 10 | mode u8 (0 neutral, 1 attitude), roll i16, pitch i16, yaw_rate i16 (−1000..1000), throttle i16 (0..1000), flags u8 (bit 0 `HOLD` since v1.7, 2026-12-10, #236; bits 1–7 reserved: sent as 0, ignored) |
| 0x80 | STATE | 28 | esp_state u8 (§3.1), override_active u8, last_ctrl_seq u32, last_ctrl_t_send_us u32, roll i16 (0.1°), pitch i16 (0.1°), heading u16 (°), vbat u16 (0.01 V), flow_x i16, flow_y i16, flow_quality u8, flow_status u8, rx_rejected u16, msp_errors u16 |
| 0x81 | FC_HEALTH | 42 | fc_alive u8, armed u8 (0, 1, `0xFF` unknown), arming_disable_flags u32, status_age_ms u16, attitude_age_ms u16, analog_age_ms u16, reply_age_ms u16, requests u32, replies u32, timeouts u32, bad_checksum u16, too_long u16, error_replies u16, unexpected u16, rc_sent u32, rc_replaced u32. ESP → ground at 5 Hz (added 2026-11-10, v1.4, #179) |
| 0x82 | FC_TELEMETRY | 48 | range_cm i16, alt_cm i32, vario_cms i16, rc[8] u16, motor[4] u16, debug[4] i16, amperage_ca i16, mah_drawn u16, modes u8, reserved u8, max_age_ms u16 (fields below). ESP → ground at 10 Hz (added 2026-12-10, v1.7, #236) |

Bytes is the payload size (`EVENT`: 2 + text length, text ≤ 64). A payload of any other size is rejected as `reject:bad_payload_size`, a type not in this table as `reject:bad_type`. Each has its own counter and counts in `rx_rejected`. Both are checked after §4 rule 2 and before rule 3, in the order of §4 (type → transport → direction → size → `mode` → `seq`), so they change no state (REQ-COM-001, REQ-COM-004).

The type numbers are the `MsgType` enum in `frame.hpp`. The values are part of the wire format and are never renumbered:

```cpp
// excerpt: MsgType
enum class MsgType : std::uint8_t {
  kHello = 0x01,
  kHelloAck = 0x02,
  kArmControlRequest = 0x03,
  kArmControlAck = 0x04,
  kResumeRequest = 0x05,
  kResumeAck = 0x06,
  kBye = 0x07,
  kConfigGet = 0x20,
  kConfigSet = 0x21,
  kConfigAck = 0x22,
  kEvent = 0x40,
  kSetpoint = 0x60,
  kState = 0x80,
  kFcHealth = 0x81, // spec v1.4 (#179): ESP -> ground, 5 Hz
};
```
Source: [`drone/lib/protocol/include/sd/frame.hpp` L20–35](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/lib/protocol/include/sd/frame.hpp#L20-L35) @ `ce9e919`

`flow_status` uses the codes from [[ThoneFlow]] §8.1 (`OK`, `LOW_QUALITY`, `INVALID_FRAME`, `STALE`, `NO_DATA`). "No data" is never sent as zero motion (VAL-01). **2026-11-09 (#102 PR 2, to confirm with the ThoneFlow work):** ThoneFlow §8.1 names the codes but gives no numbers; the gateway numbers them in that order, **0** `OK`, **1** `LOW_QUALITY`, **2** `INVALID_FRAME`, **3** `STALE`, **4** `NO_DATA`, and sends 4 while no flow sensor is fitted (never 0, which would read as valid zero motion).

`FC_HEALTH` (2026-11-10, v1.4, #179, team decision D3) is the ESP↔FC link as the ESP sees it. `fc_alive` is 1 while an FC reply to one of the ESP's requests came less than 250 ms ago (an error reply counts; a reply nobody asked for does not). `armed` is 0 or 1 from an `MSP_STATUS` under 500 ms old, else `0xFF`; `arming_disable_flags` come from the same fresh status, else 0. `rc_sent` counts the `MSP_SET_RAW_RC` frames written to the FC UART since boot. Ages are ms since the value arrived, saturated at `0xFFFE`; `0xFFFF` means never received or expired (10 s), so an unknown value never looks like a reading. The counters are the ESP's own since boot; the u16 ones saturate at 65535. `rc_replaced` counts RC frames overwritten by a newer one before they were sent (the UART budget, #123). It shares the UDP `seq` with `STATE` (one counter per transport, §1).

`SETPOINT.flags` bit 0 is `HOLD` (2026-12-10, v1.7, #236, owner decision: PC take-off and hold). When it is set, the ESP puts AUX3 (channel index 6) at 2000 µs, which turns on Betaflight ALTHOLD and POS HOLD (both on AUX3, 1700–2100 µs); when it is clear, AUX3 is 1500 µs (both off). With `HOLD` on, Betaflight reads the throttle channel as a climb rate: 1500 µs holds the height, higher climbs, lower descends (`alt_hold_deadband` 40). Bits 1–7 stay reserved: sent as 0, ignored. A neutral setpoint (`mode` 0, or zero values and flags 0) sends AUX3 at 1500 µs. **Stale or lost with `HOLD`** ([[ADR-004 ESP Failsafe|ADR-004]] §2.7): when the last accepted `SETPOINT` is `mode` 1 with `HOLD`, the ESP sends the hold output (sticks 1500 µs, throttle 1500 µs, AUX3 2000 µs) instead of neutral, both while it is stale (`T_fresh` to `T_loss`) and after it leaves `STREAMING` (link loss, `BYE` or a session switch), until a new session's ARM OK or RESUME; the pilot takes over with SD.

`FC_TELEMETRY` (2026-12-10, v1.7, #236) is what the FC measures and flies with, as the ESP last read it over MSP. It is sent at 10 Hz while a session is open (the same rule as `FC_HEALTH`) and shares the UDP `seq` with `STATE`. All fields little-endian:

| Offset | Type | Field | Meaning | MSP source |
|---|---|---|---|---|
| 0 | i16 | range_cm | Rangefinder height, cm; −1 = no reading | `MSP_SONAR_ALTITUDE` (58): i32 cm, clamped to i16 |
| 2 | i32 | alt_cm | FC altitude estimate, cm | `MSP_ALTITUDE` (109): i32 cm |
| 6 | i16 | vario_cms | Vertical speed, cm/s | `MSP_ALTITUDE` (109): the i16 after the altitude |
| 8 | 8 × u16 | rc[0..7] | The channels the FC is using, µs (Betaflight's internal order: roll, pitch, yaw, throttle, then AUX1–4; checked on the drone 2026-12-10. The ESP's own RC output is AETR) | `MSP_RC` (105): the first 8 |
| 24 | 4 × u16 | motor[0..3] | Motor outputs | `MSP_MOTOR` (104): the first 4 |
| 32 | 4 × i16 | debug[0..3] | Betaflight debug values (the `debug_mode` set on the FC) | `MSP_DEBUG` (254): the first 4 |
| 40 | i16 | amperage_ca | Current, 0.01 A | `MSP_ANALOG` (110): i16 at offset 5 |
| 42 | u16 | mah_drawn | Charge used, mAh | `MSP_ANALOG` (110): u16 at offset 1 |
| 44 | u8 | modes | bit 0 ARMED, bit 1 ANGLE, bit 2 ALTHOLD, bit 3 POSHOLD, bit 4 MSP OVERRIDE, bit 5 FAILSAFE (box 27); bits 6–7 0 | `MSP_STATUS` flight-mode flags mapped through the `MSP_BOXIDS` list (as `override_active`) |
| 45 | u8 | reserved | Sent as 0, ignored | – |
| 46 | u16 | max_age_ms | Age of the oldest value above, ms, saturated at `0xFFFE`; `0xFFFF` = some value never received | – |

Before a value is received: `range_cm` −1, the others 0, `max_age_ms` `0xFFFF`. The ESP polls `MSP_SONAR_ALTITUDE`, `MSP_MOTOR`, `MSP_ALTITUDE`, `MSP_DEBUG` and `MSP_RC` at 10 Hz each; 58, 104, 109 and 254 are added to the MSP allow-list as read-only requests with no payload. A ground before v1.7 rejects `FC_TELEMETRY` as `bad_type`, and nothing else changes.

Every TCP request has its own reply: `HELLO` → `HELLO_ACK`, `ARM_CONTROL_REQUEST` → `ARM_CONTROL_ACK`, `RESUME_REQUEST` → `RESUME_ACK`, `CONFIG_GET` / `CONFIG_SET` → `CONFIG_ACK`. `BYE` ends the session and gets no reply. `EVENT` is sent by the ESP on its own.

### 3.1 Codes (2026-11-05, #142)

A published code keeps its meaning forever. A code no longer used is marked "retired" and its number is never given to something else. Adding a code is free; changing one needs a dated entry in §8.

`STATE.esp_state` ([[ESP Link State Machine]]). A stale setpoint (`T_fresh`) is an event, not a state.

| Value | State |
|---|---|
| 0 | BOOT |
| 1 | NO_SESSION |
| 2 | SESSION_IDLE |
| 3 | STREAMING |
| 4 | LINK_FAILSAFE |

`STATE.override_active` (2026-11-16, #176). Only 1 means the FC takes the ESP's RC channels; the ground treats 2 like 0. The ESP reads it from `MSP_STATUS`, at the position of MSP OVERRIDE (permanent box ID 50) in `MSP_BOXIDS` ([[MSP Cheat Sheet]] §3).

| Value | Meaning |
|---|---|
| 0 | MSP OVERRIDE is off: the radio's sticks fly |
| 1 | MSP OVERRIDE is on: the channels in the override mask come from the ESP |
| 2 | Unknown: the box list is not read yet (or not re-read for 10 s, or the FC was silent for 250 ms or more since), the FC has no MSP OVERRIDE box (`msp_override_channels_mask` = 0), or the last `MSP_STATUS` is 500 ms old or more |

`ARM_CONTROL_ACK.result` and `RESUME_ACK.result` share one list, so a number means the same in both.

| Value | Meaning | Sent in | Example |
|---|---|---|---|
| 0 | OK | both | `ARM`: control is on. `RESUME`: back to `STREAMING` |
| 1 | wrong state | both | `ARM_CONTROL_REQUEST` while `STREAMING` or in `LINK_FAILSAFE` (which needs `RESUME_REQUEST`); `RESUME_REQUEST` outside `LINK_FAILSAFE` |
| 2 | override mask mismatch | `ARM_CONTROL_ACK` | The ground expects mask 15 (throttle included) but the drone is set up for 7 ([[ADR-010 MSP Override\|ADR-010]]). The ground must not fly |
| 3 | resume condition not met | `RESUME_ACK` | Fewer than 500 ms of neutral `SETPOINT` before the request ([[ESP Link State Machine]]) |
| 4 | FC not answering | both | No FC reply for 250 ms: nothing would apply the ground's sticks (added 2026-11-10, v1.4, #179 D2). Since 2026-11-13 (v1.4.1, #188) also when the FC has not acknowledged RC continuously for 1 s. After a failsafe, or in a new session after one, RC flows only while the ground streams `SETPOINT`s, so the ground streams neutral for ≥ 1 s before ARM or RESUME; on result 4 it keeps streaming and the **operator** retries (or `flight_interface` holds the operator's request until it has streamed long enough). The ground never sends ARM or RESUME on its own (REQ-SAF-023). `ARM_CONTROL_ACK`: checked after codes 1 and 2. `RESUME_ACK`: checked after codes 1 and 3 (D2 extended to RESUME, confirmed by the safety pilot 2026-11-10 on the #179 PR) |

`CONFIG_ACK.result`. A `CONFIG_SET` is checked in this order, and the first refusal that applies is returned, so both implementations give the same answer: **5** (state, OD-16), then 1, 2, 3, 4 (per key). The ground hears "not while streaming" whatever the key or value. `CONFIG_GET` skips the state check.

| Value | Meaning | When |
|---|---|---|
| 0 | OK | Any valid `CONFIG_GET`, or a valid `CONFIG_SET` on a Tunable key |
| 1 | unknown key | Key not in the §7.3 table, including `0xF0–0xFF` on a normal build |
| 2 | read-only | `CONFIG_SET` on an Info key (`0x01–0x3F`) |
| 3 | safety parameter, firmware only | `CONFIG_SET` on a Safety key (`0x40–0x7F`) |
| 4 | out of range | `CONFIG_SET` with a value outside the key's range (never clamped, §7.3 rule 4) |
| 5 | refused while control is enabled | Any `CONFIG_SET` while `STREAMING` (OD-16) |

Info and Safety keys are both read-only from the ground, but they get separate codes so the log tells which protection refused the write without a key table: an Info key can never change, a Safety key only changes in firmware.

`BYE.reason` (either side can send it).

| Value | Meaning | Example |
|---|---|---|
| 0 | normal | Operator stops the ground node |
| 1 | timeout | No traffic from the other side for too long |
| 2 | protocol error | The other side sent invalid input (§4 rule 5) |
| 3 | replaced by a new session | A new session was confirmed by its first valid frame (a new `HELLO` alone never ends the current session, [[ADR-005 TCP Session\|ADR-005]] entry of 2026-11-06, #156); the ESP tells the old session it has ended |

`EVENT.code` (u16): the high byte is the subsystem, the low byte the event, so a log filter on `0x01xx` shows all link events.

| Range | Subsystem | v0 codes |
|---|---|---|
| `0x00xx` | System (boot, watchdog, memory) | defined with the gateway firmware (#101) |
| `0x01xx` | Link | `0x0101` setpoint stale (`T_fresh` expired, neutral sticks; the hold output with `HOLD`, v1.7), `0x0102` `LINK_FAILSAFE` entered, `0x0103` resumed, `0x0104` failsafe output active (a new session starts while the [[ADR-004 ESP Failsafe\|ADR-004]] output still runs; added 2026-11-09, #102), `0x0105` hold failsafe (the ESP left `STREAMING`, by link loss, `BYE` or a session switch, while the last SETPOINT had `HOLD`: the ESP keeps sending the hold output, sticks centred, throttle 1500 µs, AUX3 2000, until the pilot flips SD or a new ARM OK; added 2026-12-10, v1.7, #236) |
| `0x02xx` | FC / MSP | `0x0201` FC link lost (no FC reply for 250 ms), `0x0202` FC link restored (after 250 ms of replies with no timeout since 2026-11-13, v1.4.1, #188; before that, the first reply); added 2026-11-10, v1.4, #179 D1. Sent to the current session on each change; a ground that connects later reads `FC_HEALTH` |

## 4. Receive rules

Order of the checks: rule 1, rule 2, message type, transport (§2), direction (§2), payload size (§3), `mode` (rule 4), on the ESP the late check (rule 3a), then rule 3. A frame refused before rule 3 changes no state.

1. Check, in this order: the minimum length (header + tag, else truncated), magic, version, then `payload_len` ≤ 256 and the exact length (shorter than header + `payload_len` + tag: truncated; `payload_len` > 256 or extra bytes after the tag: bad length), then the **tag** (constant time). `payload_len` is not trusted before magic and version have passed. On failure: drop and count `rx_rejected` (REQ-COM-001 to 004, old IDs REQ-VAL-01 to 04).
2. `session_id` must equal the current session.
3. A message is accepted only if `seq` is greater than the last one accepted from that sender **on the same transport** ([[ADR-003 Sequence Acceptance|ADR-003]]). Control uses `last_ctrl_seq`. Otherwise drop and count. `seq` 0 is never accepted.
   - **3a. Late check (ESP only, 2026-11-16, #171, #204):** a `SETPOINT`, `ARM_CONTROL_REQUEST` or `RESUME_REQUEST` that arrived too long after it was sent is rejected as `reject:late`, with its own counter, counted in `rx_rejected`. It runs after rule 4 and before rule 3, so a late frame changes no state.
     - `lag = rx_time_us − t_send_us`, both u32 µs; only differences of lags are used, read as int32, so the wrap of either clock does not matter. The ESP's receive clock is `millis() × 1000` (it wraps at 2^32 µs too).
     - `offset` = the lowest lag seen in the session. It is **seeded from the session's `HELLO`** (a live TCP exchange, bounded to 100 ms by the ground, REQ-SAF-024), so a ground delayed from the start is caught too. It may rise by at most **200 ppm** of the time since it was last lowered (clock drift); a frame with a lag below `offset` + that allowance sets a new `offset`, but only once it is accepted. That time is counted in 64 bits from every ESP loop (`Receiver::keep_time`), so the allowance keeps growing past the 71.6 min u32 wrap even when no control frame comes for an hour (TCP: ARM / RESUME only; #205 review). `late_bound_ms` is clamped to 10 s.
     - **Every ground client must enforce REQ-SAF-024** (refuse a `HELLO_ACK` more than 100 ms after its `HELLO`, then open a new handshake with a new nonce). The ESP cannot tell a slow `HELLO` from a fresh one and seeds the offset from it, so a client that accepts a delayed handshake gets a wrong offset for the whole session. Done in `sd_protocol.ground` (used by `flight_interface`) and `drone/tools/bench/ground_link.py`.
     - Late: `lag − offset − allowance` > **200 ms** (`LinkConfig::late_bound_ms`), or `lag − offset` < −1 s: no real path is that much faster than the `HELLO`'s, so it is a frame held back 35.8–71.6 min whose u32 difference wrapped (#205 review). Known limit of u32 µs times: a frame held back almost exactly 2^32 µs (71.58 min, within about −1 s / +0.2 s) still looks on time; the seq window and the session's `T_loss` failsafe still apply. Provisional until 2026-11-25; **confirmed** by the ESP-S1-09 re-run with the real `t_send_us` (#219, safety pilot BrunoBMFT, [[ESP Bench Test Plan]] §4). Criterion: No extra failsafe from refusing frames younger than the bound. A stall that only delivers frames older than the bound counts as a link loss, and the failsafe it causes is expected.
     - Not checked, on purpose: `CONFIG_GET` / `CONFIG_SET` (refused while STREAMING, so a late one can never steer the drone; a TCP retransmission may legitimately be 200 ms late), `BYE` (ending a session late is the safe direction) and `HELLO` (REQ-SAF-024). A refused late `ARM_CONTROL_REQUEST` or `RESUME_REQUEST` only means the operator tries again.
     - Why: someone who jams the ESP while recording the ground's frames, then releases them in order, would otherwise keep STREAMING alive on old sticks (known limit of PR #170). On the three ESP-S1-09 cage runs the 200 ms bound rejects every frame held back by 250 ms or more and adds no `T_loss` silence (#171; replay test `LateReplay.TheS109CageRunsGetNoExtraFailsafe`, run locally from the bench logs; the logs are not in the repo).
4. Range check (REQ-COM-002): the clamps are the v0 range check. Values are clamped; the ESP maps −1000..1000 → 1000..2000 µs as `1500 + v/2` (integer division, rounding toward 1500), and throttle 0..1000 → 1000..2000 µs. A `SETPOINT` with `mode` other than 0 or 1 is rejected as `reject:bad_mode`, with its own counter, and counted in `rx_rejected`. The `mode` check runs **before rule 3**, so a rejected `SETPOINT` does not move `last_ctrl_seq` and changes no state (REQ-COM-004). The maximum tilt stays in Betaflight (`angle_limit`), not in the protocol.
5. Malformed TCP input (REQ-COM-019): a bad tag is dropped and counted, and the connection stays open. A bad magic, version or length closes the TCP connection, because the framing can no longer be trusted. On TCP a frame shorter than its `payload_len` says is not yet complete: the receiver waits for more bytes, it is not "truncated". An unknown type or a wrong payload size (§3) is dropped and counted, and the connection stays open: the framing is intact. None of these triggers the failsafe on its own: only `T_loss` does (§7.2).

The reject reasons of rule 1 are the `RxError` values the library returns; every one is dropped and counted:

```cpp
// excerpt: RxError (rule 1)
// Why a frame was rejected. Every reject is dropped and counted (REQ-COM-004).
enum class RxError : std::uint8_t {
  kOk = 0,
  kTruncated,  // shorter than header + tag, or than payload_len says
  kBadMagic,   // not "SD"
  kBadVersion, // version byte is not kWireVersion
  kBadLength,  // payload_len > kMaxPayload, or bytes after the frame
  kBadTag,     // HMAC tag does not match
};
```
Source: [`drone/lib/protocol/include/sd/frame.hpp` L46–54](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/lib/protocol/include/sd/frame.hpp#L46-L54) @ `ce9e919`

## 5. Command → RC channel mapping (resolves FC-08 in [[ESP_to_FC]])

`MSP_SET_RAW_RC` always carries **8 channels in AETR order**: `[roll, pitch, throttle, yaw, aux1..aux4]`.

| Channel | Source | Neutral |
|---|---|---|
| roll, pitch, yaw | SETPOINT, clamped | 1500 |
| throttle | SETPOINT (only used when masked: mask 15, mask 111 since v1.7) | 1000 |
| aux1, aux2, aux4 | **never driven by the ground**. The ESP sends 1500. aux1 (arm, SA) and aux4 (MSP OVERRIDE, SD) are never in the mask, so the radio alone arms and takes over. Since v1.7 aux2 is in mask 111 and stays at 1500 (ANGLE on, 1300–2100 µs) | 1500 |
| aux3 | Until v1.6: 1500, not in the mask. Since v1.7 (owner decision 2026-12-10, #236: PC take-off and hold, mask 111 = roll, pitch, throttle, yaw, aux2, aux3): `SETPOINT.flags` bit 0 `HOLD`, 2000 µs when set (ALTHOLD + POS HOLD on), 1500 µs when clear (§3) | 1500 |

Clamps apply on the ground **and** on the ESP, the last point under team control (FC-08).

**Yaw sign (wire convention, agreed on #244, 2026-12-07):** a positive SETPOINT `yaw_rate` is stick right (above 1500 µs), so the drone turns **clockwise seen from above**, Betaflight's own convention. The ESP passes the value straight through. This settles the SETPOINT convention only, not the ROS signs: `/control/attitude_setpoint` uses REP-103 (+ = turn left) for now and may change in a later issue; if it does, only the flip in `flight_interface` moves. When the ESP backend gets a mapping from ROS to SETPOINT (today it sends mode 0, [[ADR-025 flight_interface Ground Node|ADR-025]] F6), it must flip the sign the same way the PX4 backend does (REP-103 + = turn left → SETPOINT yaw −; ThiagoTEP), and come with a unit test that pins the sign, like `test_flu_to_frd_keeps_roll_and_flips_pitch_and_yaw_rate` for the PX4 backend (Dot99; BrunoBMFT as safety pilot).

In the C++ library, `setpoint_to_rc` (#99) does only the clamp and map step. Choosing neutral for `mode 0`, a stale setpoint or an unmasked throttle is the link state machine's job (#102).

## 6. Test vectors

Stored in `drone/tests/vectors/*.json` in the software repo (format in `drone/tests/vectors/README.md`; the files are generated by `drone/tests/vectors/generate.py`). The C++ (#99) and Python (#100) implementations must both pass every vector in CI ([[Testing Strategy]]). List agreed at the 2026-11-03 review:

| Group | Cases | Proves |
|---|---|---|
| 1 Valid frames | One per message type in §3 (`FC_TELEMETRY`: `fc_telemetry_holding`, `fc_telemetry_nothing_received`, v1.7) | Both sides encode and decode the same bytes |
| 2 HMAC | Tag with the PSK (`HELLO`) and with each direction key; a reflected frame (sealed for the other direction); one flipped payload bit; one flipped tag bit | Any changed bit, and any reflection, is rejected |
| 3 Header | Wrong magic, wrong version, `payload_len` > 256, length mismatch, truncated frame; unknown type (`bad_type`) and wrong payload size for the type (`bad_payload_size`, added 2026-11-05) | Garbage is rejected before it is read (§4 rule 1, §3 sizes) |
| 4 Session | Wrong `session_id`; `session_id` 0 outside `HELLO` | Other sessions are rejected (§4 rule 2) |
| 5 Sequence | In order, duplicate, older, gap (accepted, counted), `seq` 0, `seq ≥ 2^31` | Anti-replay ([[ADR-003 Sequence Acceptance\|ADR-003]]) |
| 6 Clamps and mapping | −1000 / 0 / +1000 → 1000 / 1500 / 2000 µs, out of range clamped, throttle 0..1000, aux 1500 with flags 0, `HOLD` → aux3 2000 µs (`hold_flag_aux3_high`, v1.7), `mode` 2 rejected (`reject:bad_mode`) and then a valid `SETPOINT` with the same `seq` accepted | The RC channels sent to the FC (§4–5) |
| 7 Configuration (added 2026-11-05) | One `CONFIG_ACK` encoding per result 0–5 | Config replies (§3.1). The check order (state first) and the replies per key group need the ESP state and key table, so they are tested in the link state machine (#102), not in the shared vectors |
| 8 Reserved bits and transports (added 2026-11-05) | Header `flags` bit 0 set and `SETPOINT.flags` ≠ 0 are accepted (since v1.7 bit 0 is `HOLD`, bits 1–7 ignored); TCP and UDP `seq` counted apart; `HELLO_ACK` tagged with the PSK; a frame on the wrong transport or from the wrong side refused | The 2026-11-05 decisions (§7.5, §2) |
| 9 Handshake (added 2026-11-05, #152) | The ESP accepts `HELLO`, the ground `HELLO_ACK`; each refuses the other's frame and any other PSK-tagged type; wrong `session_id` and seq ≠ 1 refused | The pre-session rule (§1) |

For example, group 3 `wrong_magic` is the reference `SETPOINT` with `SE` instead of `SD`. The bytes read: magic `53 45`, version `01`, type `60`, flags `00`, reserved `00`, `payload_len` `0a 00` (10), `session_id` `78 56 34 12`, `seq` `07 00 00 00`, `t_send_us` `e8 03 00 00`, then 10 payload bytes and the 8-byte tag. The tag is recomputed, so the magic is the only fault:

```jsonc
// excerpt: group 3, wrong_magic (key line left out)
{
  "name": "wrong_magic",
  "description": "Magic 'SE' instead of 'SD'; the tag is recomputed so the magic is the only fault",
  ...
  "bytes": "5345016000000a007856341207000000e803000001640038ff0000f40100de307f06c4dd38a3",
  "expect": "reject:bad_magic"
}
```
Source: [`drone/tests/vectors/3_header.json` L2–8](https://github.com/SEAME-pt/SEA-ME_Team1_ROSRangers/blob/ce9e919527866acafd4ae65ef16d7c87b64c7d4e/drone/tests/vectors/3_header.json#L2-L8) @ `ce9e919`

- A vector is one fixed example: `name`, `key`, `fields`, `bytes` (hex) and `expect` (`accept` or `reject:<reason>`). Groups 5, 6 and 8 list several steps; group 6 also lists the expected channels; group 9 says which side (`handshake`) checks the frame.
- The test key is 32 bytes `00 01 … 1F`. It is committed and used only for tests, never the real PSK.
- Adding a vector is free. Changing or deleting one changes the protocol and needs a dated entry in §8.

## 7. Decisions of the 2026-11-03 review

Attendees: Guilherme, Bruno, Paulo. These close the three items that were open in v0.1 (OD-04, OD-06, configuration keys).

### 7.1 Ports (OD-04, 11:10)

Static IPs are set by [[ADR-006 Network|ADR-006]].

| Port | Use | Status |
|---|---|---|
| UDP 5759 | Control and telemetry (told apart by `type`) | v0 |
| TCP 5759 | Session | v0 |
| 5760 | Reserved for a future channel. Until the gateway firmware (#101) replaces it, this is the transparent bridge's port | reserved |
| TCP 5761–5768 | Betaflight SITL on the PC (UART1–8). Never used | taken |
| UDP 5770 | Diagnostic builds only: timing test (bridge, `esp_diag_timing`); ~~FC status view (pre-release gateway env `esp_gateway`, compiled in only with `WITH_STATUS_VIEW=1`, dropped when #102 sends `STATE`)~~ dropped 2026-11-09: the gateway sends `STATE` (#102) | test |
| UDP 5771 | Watchdog test, diagnostic build only | test |

- 5759 and not 5760: the transparent bridge forwards every byte on UDP 5760 to the FC. Protocol traffic sent to a drone that still runs the bridge then gets no answer instead of reaching the FC.
- New data is first a new message `type` on these ports. A new port only for a separate program or transport, and a new UDP port must fit the ESP's limit of 4 UDP sockets (`MEMP_NUM_UDP_PCB`).

### 7.2 Freshness and link loss (OD-06, 11:12)

| Timer | Value | Counted from | On expiry | Recovery |
|---|---|---|---|---|
| `T_fresh` | **150 ms** | Last accepted `SETPOINT` (ESP receive clock, OD-10) | Neutral sticks: roll/pitch/yaw 1500, throttle not taken from the ground. The drone levels in Angle mode | Next valid `SETPOINT` is used at once |
| `T_loss` | **250 ms** (unchanged, [[ADR-004 ESP Failsafe\|ADR-004]]) | Last accepted control message | `LINK_FAILSAFE` | Only through `RESUME_REQUEST` ([[ESP Link State Machine]]) |

- "No command" is not "no link". The ground sends `SETPOINT` at a fixed 50 Hz at all times. With no gesture it sends `mode 0` (neutral). So an operator who does not gesture never triggers the failsafe; only real link loss does.
- Liveness comes from accepted UDP control messages, never from the Wi-Fi or TCP state ([[ADR-005 TCP Session|ADR-005]], REQ-COM-016). There is no separate heartbeat message in v0: the setpoint stream is the heartbeat.
- Why 150 ms: silences per 10 min at 50 Hz ([[ESP Bench Test Plan]] §4).

| Run | ≥ 100 ms | ≥ 150 ms | ≥ 200 ms | ≥ 250 ms |
|---|---|---|---|---|
| Close range, ESP-S1-05 (3 runs) | 15–19 | 2–4 | 0–1 | 0 |
| Close + TCP load, ESP-S1-07 (3 runs) | 28–37 | 0–4 | 0–1 | 0 |
| Cage, ESP-S1-09 runs 1 and 3 | 94–103 | 20–24 | 4–6 | 0–1 |
| Cage, ESP-S1-09 run 2 (worst case) | 205 | 66 | 28 | 11 |

### 7.3 Configuration keys (11:28)

`key` is one byte. Its range says what the key is and who may change it.

| Range | Group | Access |
|---|---|---|
| `0x00` | Invalid, never used | – |
| `0x01–0x3F` | Info (versions, IDs) | Read-only |
| `0x40–0x7F` | Safety parameters (timeouts, limits) | Read-only from the ground, set in firmware only |
| `0x80–0xBF` | Tunable (rates, logging) | Read and write |
| `0xC0–0xEF` | Reserved. A new group is defined here by a dated entry in §8 | – |
| `0xF0–0xFF` | Diagnostic builds only | Test firmware only |

Rules:

1. Every key belongs to a range. No key outside a defined range.
2. A key number is never reused or renumbered. An unused key is marked "retired" and keeps its number.
3. An unknown key is answered with "unknown key", so a newer ground can find out what an older firmware supports.
4. Writes out of range are refused, never quietly clamped.
5. No writes while control is enabled (OD-16).
6. No saving across reboots in v0: after a reboot the ESP is back to its defaults.
7. Every key is documented: number, name with its unit (`_ms`, `_hz`), range, default, access, version added.
8. Adding a key = next free number in its range + a new row below + `config_table_version` + 1. No protocol change.
9. More than 256 keys would need a two-byte key, which is a new protocol version.

v0 keys:

| Key | Name | Unit | Range | Default | Access |
|---|---|---|---|---|---|
| `0x01` | `config_table_version` | – | – | 1 | RO |
| `0x02` | `proto_version` | – | – | 1 | RO |
| `0x40` | `t_loss_ms` | ms | – | 250 | RO |
| `0x41` | `t_fresh_ms` | ms | – | 150 | RO |
| `0x42` | `setpoint_limit` | ± units | – | 1000 | RO |
| `0x80` | `telemetry_rate_hz` | Hz | 1–50 | 25 | RW |
| `0x81` | `event_level` | – | 0–3 | 1 | RW |

`telemetry_rate_hz` fixes the v0 telemetry rate ([[ADR-008 Telemetry Transport|ADR-008]]: 20–50 Hz). Default 25 Hz since 2026-11-05 (#142, was 20): the rate at which the ESP polls `MSP_ATTITUDE` ([[ADR-009 ESP to FC Link|ADR-009]]), so every attitude reading is sent once. No firmware shipped the old default, so `config_table_version` stays 1.

### 7.4 Implementation of the port changes

Done in #101 (2026-11-06): the diagnostic builds and their scripts moved from the old ports (timing 5761, TCP echo 5762, watchdog 5763) to 5770, 5759 and 5771. Recorded bench results keep the ports they were measured with.

### 7.5 Items decided on 2026-11-05 (GitHub #142)

Left open by the review for lack of time, decided in writing on #142. Applied in §1, §3, §4, §6 and §7.3.

| Item | Decision |
|---|---|
| Reply to `CONFIG_GET` / `CONFIG_SET` (REQ-COM-018) | New `0x22 CONFIG_ACK`: key u8, result u8, value i32. Results in §3.1, with Info (2) and Safety (3) refusals told apart |
| Header `flags` bit 0 "ack requested" | Removed in v0: reserved, sent as 0, ignored. Every request already has its own reply (§3) |
| `result`, `BYE.reason`, `EVENT.code` values | §3.1. Event codes grouped by range, never reused |
| `STATE.esp_state` values | 0 BOOT, 1 NO_SESSION, 2 SESSION_IDLE, 3 STREAMING, 4 LINK_FAILSAFE. A stale setpoint is an event, not a state |
| `SETPOINT.flags` | Reserved in v0: sent as 0, ignored. **2026-12-10 (v1.7, #236):** bit 0 is `HOLD` (§3); bits 1–7 stay reserved |
| Key that tags `HELLO_ACK` | The PSK (§1, ADR-002 entry of 2026-11-05) |
| `seq` | One counter per sender, per session, per transport, from 1. `HELLO` and `HELLO_ACK` use 1. Only `seq > last seen` on that transport is accepted (§4 rule 3, ADR-003 entry of 2026-11-05) |
| Range limits (REQ-COM-002) | §4 clamps are the v0 range check; `mode` other than 0 or 1 rejected (`bad_mode`) before the sequence check, so it changes no state; max tilt stays in Betaflight (`angle_limit`) (§4 rule 4) |
| Repeated malformed TCP input (REQ-COM-019) | Bad tag: drop and count. Bad magic, version or length: close the TCP connection. Never triggers the failsafe on its own (§4 rule 5) |
| Wi-Fi re-association (REQ-COM-023) | To be settled with the gateway firmware (#101). Still open, tracked in [[Open Questions]] |
| `telemetry_rate_hz` default | 25 Hz, not 20 (§7.3) |

Found while writing the C++ library (#99) and decided on 2026-11-16 (GitHub #149):

| Item | Decision |
|---|---|
| `STATE.rx_rejected` width | The ESP counts in 32 bits (the total over every receiver since boot) and sends the low 16 bits: the field **wraps** to 0 after 65,535, so new rejects always show, also during a flood. The ground counts the wraps: a value lower than the previous one means +65,536 (`sd_protocol.WrapCounter`). The ground also restarts the total (from that `STATE`'s value) when a `STATE` comes more than 3 s (`flight_interface`'s `RECONNECT_AFTER`) after the previous one: an inactive ground keeps its session with no `STATE` for any length of time, and the count may wrap unseen in such a gap (#223 review). So within one count a wrap is missed only with 65,536 rejects within 3 s, ~22,000 refused frames per second into an ESP8266, not reachable. A replayed or reordered `STATE` can't fake a wrap: the ground feeds `WrapCounter` only from `STATE`s its Receiver accepted, in order, and the Receiver accepts only a `seq` newer than the last one ([[ADR-003 Sequence Acceptance\|ADR-003]]), so an older `STATE` never reaches `update()`. Wraps before the ground's first `STATE` are not known; the total is for diagnostics only. The ground calls `reset()` on **every new session** (each `HELLO_ACK`): `STATE` has no boot id, so a reboot (e.g. 500 → 3) would otherwise look like a wrap, a false jump of 65,536 rejects. A reboot always ends the session; wraps of an earlier session on the same boot are forgotten |
| Frames with no session open | Counted in `rx_rejected` (`reject:no_session`, UDP with no session, bad `HELLO`) |
| Per-reason and ADR-003 counters (`bad_tag`, `duplicate_seq`, `old_seq`, gaps, …) | Not sent to the ground in v0: `STATE` carries the total only. The per-reason counters stay in the library, where the unit tests and the golden vectors check them. Revisit in Module 2 (a `CONFIG_GET` Info key or an `EVENT` per counter) |

Unit tests: `LinkTest.StateRxRejectedCountsNoSessionAndWraps` (C++), `test_counters.py` (Python). No wire change: same field, same size. Saturating at 65,535 was considered and dropped, because the ground would stop seeing new rejects once it got there.

Only `rx_rejected` wraps. The u16 counters of `FC_HEALTH` (§3) keep saturating at 65,535 on purpose: they describe the ESP↔FC link, which no one on the network can drive, and a value stuck at 65,535 already says "this link is broken". `rx_rejected` is the one counter an attacker can drive (a flood of forged frames), so it must keep moving. Code that subtracts two raw `rx_rejected` values does it mod 65,536 (`(after - before) & 0xFFFF`).

## 8. Changelog

| Date | Version | Change |
|---|---|---|
| 2026-10-12 | 0.1 | Draft. |
| 2026-11-03 | 1.0 | Design review (Guilherme, Bruno, Paulo; #97). Accepted: ports (§7.1), `T_fresh` = 150 ms and "no command is not no link" (§7.2), configuration keys (§7.3), test vector list (§6). Session key formula copied from ADR-002 (§1). Open items listed in §7.5. |
| 2026-11-05 | 1.1 | Open items decided on GitHub #142 (§7.5): `CONFIG_ACK` (0x22), code lists (§3.1), header and `SETPOINT` flags reserved, `HELLO_ACK` tagged with the PSK, `seq` per transport, range check with `bad_mode` checked before the sequence window, `CONFIG_SET` state check before the per-key checks, and malformed TCP input (§4 rules 3–5), `telemetry_rate_hz` default 25 Hz. Payload sizes per type, `bad_type` and `bad_payload_size` (§3), `HELLO_ACK` header `session_id` (§1), `CONFIG_ACK.value` and `CONFIG_GET.value` (§3). Test vector groups 7 and 8 added, group 3 extended (§6). Wi-Fi re-association left to #101. |
| 2026-11-05 | 1.1.1 | From the C++ library (#99). New receive check: `reject:wrong_transport` (§2), found by the #99 review, so a frame cannot be replayed on the other transport. Clarifications, no wire change: length rule (§4 rule 1), `seq` 0 never accepted (§4 rule 3, §6 group 5), check order and TCP partial frames (§4 rules 1 and 5), mapping rounding (§4 rule 4), library scope (§5), vectors README (§6). Counter reporting left open in #149 (§7.5). |
| 2026-11-05 | 1.2 | One key per direction (#150, decided by the team; [[ADR-002 Message Integrity\|ADR-002]] entry): in-session tags use the `"g2e"` / `"e2g"` keys (§1), so a reflected frame is refused. Pre-session rule (§1): the ESP accepts only `HELLO` and the ground only `HELLO_ACK`; **not enforced in code yet** (#152, before #101/#102). **Wire change:** the tag of every in-session frame changes; no firmware had shipped. Group 2: `setpoint_signed_with_session_key` replaced by one vector per direction and one reflected frame per direction (§6). |
| 2026-11-05 | 1.3 | The rules of v1.2 are enforced in code (#152): each side accepts only the types the other side sends (`reject:wrong_direction`, §2); the pre-session checks of `HELLO` / `HELLO_ACK` (§1: `wrong_direction`, `wrong_session`, `bad_seq`). The C++ library derives only the direction keys (`derive_keys`, the session key is wiped inside). Vector group 9 and one more group 8 vector (§6). Also stated: `HELLO` / `HELLO_ACK` are checked only from TCP, the nonces and `session_id` come from a hardware or OS random source and never repeat (§1), and a reflected `BYE` is the one exception to the direction check (§2). |
| 2026-11-06 | 1.3.1 | Diagnostic ports moved as planned in §7.4 (#101). UDP 5770 is also the gateway's read-only FC status view in diagnostic builds, until #102 sends `STATE` (§7.1). No wire change. |
| 2026-11-06 | 1.3.2 | A new `HELLO` does not end the current session: the new one is pending until its first valid frame (#156, ADR-005 entry; §3.1 `BYE` reason 3). No wire change. |
| 2026-11-09 | 1.3.3 | `flow_status` numbers 0–4 in the ThoneFlow §8.1 order, to be confirmed (§3). `EVENT` code `0x0104` failsafe output active (§3.1), required by the safety pilot in the review of PR #170: the ground sees that the ADR-004 output still runs although `esp_state` is NO_SESSION or SESSION_IDLE. The gateway's 5770 status view is dropped (§7.1). Codes only added: no other wire change. |
| 2026-11-10 | 1.4 | New message `FC_HEALTH` (0x81, UDP, ESP → ground, 5 Hz, §3), `ARM_CONTROL_ACK.result` 4 "FC not answering" and `EVENT` codes `0x0201` / `0x0202` (§3.1). Team decision on #179 (D1–D3). `STATE` is unchanged; a v1.3 ground that receives `FC_HEALTH` rejects it as `bad_type` and nothing else changes. Golden vector `fc_health_fc_lost` (§6, group 1) |
| 2026-11-13 | 1.4.1 | No wire change. Result 4 also covers "RC not acknowledged for 1 s" (§3.1), and `FC_LINK_RESTORED` comes only after 250 ms of replies with no timeout (#188, safety pilot's rules from the #183 review). |
| 2026-11-16 | 1.4.2 | No wire change. Counter reporting decided (#149, §7.5): `STATE.rx_rejected` wraps to 0 after 65,535 and the ground counts the wraps (`WrapCounter`); it counts no-session frames; the per-reason and ADR-003 counters are not sent in v0. The ESP used to saturate at 65,535. |
| 2026-11-16 | 1.5 | Late check (§4 rule 3a, #204, safety pilot's decision on spike #171): `reject:late` for `SETPOINT`, `ARM_CONTROL_REQUEST` and `RESUME_REQUEST` more than 200 ms (provisional) late against the session's offset (seeded from `HELLO`, 200 ppm drift). The ground's `t_send_us` is `CLOCK_MONOTONIC_RAW` (§1). Same bytes on the wire; a frame held back is now refused. Vectors `late_setpoint_rejected`, `late_across_both_wraps`, `late_held_40_min`, `late_drift_allowance_past_71_min` (§6, group 5). Every ground client drops a `HELLO_ACK` later than 100 ms and starts a new handshake (REQ-SAF-024): `sd_protocol.ground` (so `flight_interface`'s ESP backend) and `drone/tools/bench/ground_link.py`. The drift allowance's time is 64-bit (no wrap after 71.6 min), `late_bound_ms` is clamped to 10 s (#205 review). (v1.5 was planned for the `override_active` values of #176, PR #198; they become v1.6.) |
| 2026-11-19 | 1.6 | `STATE.override_active` values (§3.1, #176): 0 off, 1 on, 2 unknown. The gateway sent 0 until now. Same size and layout; a ground that reads "not 0" as "on" must read "1" instead. `MSP_BOXIDS` on the allow-list ([[MSP Cheat Sheet]] §3), team decision on #176. |
| 2026-11-19 | 1.6.1 | No wire change. §7.5 states when a `rx_rejected` wrap can be missed and why a replayed `STATE` can't fake one; the ground restarts the total after a `STATE` gap longer than 3 s, so a missed wrap needs 65,536 rejects within 3 s (#149, PR #223, BrunoBMFT's and ThiagoTEP's reviews). |
| 2026-11-20 | 1.6.2 | No wire change. Glossary: `LINK_FAILSAFE` is left through `RESUME_REQUEST`, a confirmed new session or a `BYE`, as in [[ESP Link State Machine]] §1 and §1.1 (it said "only `RESUME_REQUEST`"). Code excerpts from `frame.hpp` and `3_header.json` added in §1, §3 and §6 (#214). |
| 2026-11-25 | 1.6.3 | No wire change. The late bound of 200 ms (§4 rule 3a) is **confirmed**, no longer provisional (#219, safety pilot BrunoBMFT). ESP-S1-09 re-run with the real `t_send_us`, 3 cage runs: in normal traffic nothing was refused (worst lateness 78 ms); one ~400 ms Wi-Fi stall delivered only frames 215–456 ms late, which were refused and caused one link failsafe at every bound from 100 to 250 ms. The criterion is stated as: "No extra failsafe from refusing frames younger than the bound. A stall that only delivers frames older than the bound counts as a link loss, and the failsafe it causes is expected." `kLateBoundMs` unchanged. |
| 2026-12-07 | 1.6.4 | No wire change. Yaw sign of `SETPOINT.yaw_rate` written down (§5): + = stick right = clockwise seen from above; a future ROS → SETPOINT mapping in the ESP backend flips the REP-103 sign and pins it with a unit test. Agreed on #244 (ThiagoTEP, Dot99, BrunoBMFT). |
| 2026-12-10 | 1.7 | Owner decision 2026-12-10, #236: PC take-off and hold, mask 111. New message `FC_TELEMETRY` (0x82, UDP, ESP → ground, 10 Hz, 48 bytes, §3): rangefinder height, FC altitude and vario, the RC channels the FC uses, motors, debug values, current, mAh, flight modes and the oldest value's age. `SETPOINT.flags` bit 0 `HOLD` (was reserved, §3, §5, §7.5): AUX3 2000 µs = Betaflight ALTHOLD + POS HOLD. Same `SETPOINT` size; a v1.6 ESP ignores `HOLD`, and a v1.6 ground rejects `FC_TELEMETRY` as `bad_type`. Vectors `fc_telemetry_holding`, `fc_telemetry_nothing_received` (§6, group 1) and `hold_flag_aux3_high` (group 6). |

## 9. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **FC_HEALTH** | Telemetry message 0x81 (v1.4, #179): the ESP↔FC link as the ESP sees it, at 5 Hz: FC alive, armed, arming flags, value ages, request/reply counts, RC frames sent and replaced. |
| **FC_TELEMETRY** | Telemetry message 0x82 (v1.7, #236): what the FC measures and flies with, at 10 Hz: rangefinder height, altitude estimate, vario, RC channels in use, motors, debug values, current, mAh, flight modes, oldest value's age. |
| **HOLD flag** | `SETPOINT.flags` bit 0 (v1.7, #236): the ESP puts AUX3 at 2000 µs, so Betaflight holds the height (ALTHOLD) and the position (POS HOLD); the throttle channel becomes a climb rate around 1500 µs. |
| **FC alive** | An FC reply to one of the ESP's requests came less than 250 ms ago; otherwise the FC is lost (EVENT 0x0201). |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **TCP** | Transmission Control Protocol: reliable, ordered, connection-oriented transport. |
| **Telemetry** | Periodic data sent from a system to report state, measurements, or health. |
| **UDP** | User Datagram Protocol: connectionless transport suited to refreshed, time-sensitive data. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **REQ** | Requirement ID of the form `REQ-<SYS, NAV, SEN, COM, CTL, SAF, PWR, SW or HW>-NNN`, used for traceability. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **HMAC** | Hash-based Message Authentication Code: a keyed tag that proves a message came from someone holding the key (ADR-002 uses a truncated HMAC-SHA256). |
| **PSK** | Pre-shared key: a secret agreed in advance (Wi-Fi password, HMAC key). Never committed. |
| **T_loss** | The ESP link-failsafe timeout: no accepted control message for this long enters LINK_FAILSAFE (initial 250 ms, ADR-004). |
| **T_fresh** | Maximum age of the last accepted setpoint (150 ms, §7.2). Older → neutral sticks until the next valid setpoint; no failsafe. |
| **LINK_FAILSAFE** | ESP state after `T_loss` without an accepted control message. Left through `RESUME_REQUEST`, a confirmed new session, or a `BYE` (to NO_SESSION, the ADR-004 output continues) ([[ESP Link State Machine]]). |
| **Result / reason code** | Number in a reply (`result`, `reason`, `code`) that says why something happened, so the ground can act on it and log it (§3.1). Never reused. |
| **Configuration key** | One-byte number in `CONFIG_GET` / `CONFIG_SET` that names one setting on the ESP (§7.3). |
| **Test vector** | One fixed example (fields, exact bytes, expected result) that both the C++ and the Python implementation must pass (§6). |
| **SITL** | Software In The Loop: the flight controller firmware running as a program on the PC (Betaflight SITL uses TCP 5761+). |
| **SoftAP** | The Wi-Fi access point run by the ESP8266 itself ([[ADR-006 Network\|ADR-006]]). |
| **Saturate / wrap** | What a counter does at its maximum: stay there, or restart from 0. `STATE.rx_rejected` wraps, and the ground counts the wraps (§7.5, #149). |
| **Late check** | The ESP refuses a control frame that arrived too long (200 ms, confirmed 2026-11-25, #219) after it was sent, measured against the session's offset between the ground's `t_send_us` and its own clock (§4 rule 3a, #204). |
| **`CLOCK_MONOTONIC_RAW`** | A Linux clock that only counts up, at the hardware's rate; unlike `CLOCK_MONOTONIC`, NTP/chrony cannot speed it up or slow it down. The ground stamps `t_send_us` with it (§1). |
| **Gateway** | The ESP firmware that replaces the transparent bridge (#101): it talks MSP to the FC itself, with an allow-list, and never forwards network bytes to the FC. |
| **Transparent bridge** | The first custom ESP firmware: every UDP 5760 byte goes to the FC UART and back, unchanged. Kept as a bench tool. |
| **Pending session** | A new session after a `HELLO`, not yet confirmed by a valid frame under its keys; the current session keeps running meanwhile (§3.1, #156). |
| **Session key** | `HMAC-SHA256(PSK, "sess" \|\| ground_nonce \|\| esp_nonce)`, from which the two direction keys are derived. It tags nothing and is wiped after that (§1, [[ADR-002 Message Integrity\|ADR-002]]). |
| **Direction key** | The key that tags frames going one way: ground→ESP (`"g2e"`) or ESP→ground (`"e2g"`) (§1, #150). |
| **Reflection** | Sending a node one of its own frames back. Refused because each direction has its own key (§1), and each side accepts only what the other sends (§2). |
| **Role** | Which side a receiver belongs to, ESP or ground. It decides which message types are accepted (§2). |
| **AETR** | Raw receiver channel order: roll (A), pitch (E), throttle (T), yaw (R), then AUX. |
