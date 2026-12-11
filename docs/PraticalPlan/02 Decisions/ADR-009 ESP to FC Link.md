---
title: ADR-009 — ESP ↔ FC Physical Link and Protocol
type: adr
status: accepted
date: 2026-10-12
updated: 2026-12-04
project: SEA autonomous drone
aliases:
  - D09
tags:
  - adr
  - msp
  - uart
---

# ADR-009 — ESP ↔ FC Physical Link and Protocol

> [!success] Status: ACCEPTED (team, 2026-10-12). Bench validation still required ([[ESP_to_FC]] §11).
> Accepts **P1** and resolves **FC-03** in [[ESP_to_FC]].

## 1. Decision

- **UART**, MSP v1 framing (v2 for any command ID above 255), **115200 baud** 8N1. This is Betaflight's default MSP baud. Change it only on measured need.
- The ESP polls the FC (`MSP_ATTITUDE` 25 Hz, `MSP_ANALOG` / `MSP_STATUS` 5 Hz) and sends `MSP_SET_RAW_RC` at 50 Hz. That is well under 30% of the UART capacity ([[System Overview]]).
- The gateway **allow-lists** MSP commands. It never forwards raw MSP from the network ([[MSP Cheat Sheet]]).

## 2. Consequences

- Answers TEL-05: one scheduler on the ESP owns the UART, so polling and override frames never collide.
- **2026-11-16 (#176, accepted by the team the same day):** the ESP also polls `MSP_BOXIDS` (119) at 1 Hz. It is read-only and ESP-originated, and it is never forwarded. It finds where MSP OVERRIDE (permanent box ID 50) sits in the `MSP_STATUS` mode flags, so `STATE.override_active` can be reported. Cost: a 6-byte request and a reply of at most 38 bytes (32 IDs + framing) once a second, under 0.5 % of the UART; a second page (7-byte request) only on an FC with more than 32 modes. The `MSP_API_VERSION` poll (1 Hz, #102) was already added the same way. See [[MSP Cheat Sheet]] §3.

- **2026-11-30 (#252): the FC answers MSP at 500 Hz, `serial_update_rate_hz = 500`.** Accepted by BrunoBMFT on #252 the same day, on conditions (below).
  - **Why:** Betaflight answers MSP once per pass of its SERIAL task, which runs at `serial_update_rate_hz`: default 100 Hz, range 100–2000, low priority (2026.6.2 `fc/tasks.c`, `cli/settings.c`). With one request in flight, each exchange then takes about 19 ms. RC at 50 Hz took almost every slot, so the polls starved: on the drone on 2026-11-26 the status went 1–3 s stale and attitude up to 3.2 s. The UART itself is not the limit (the 30 % figure in §1 still holds); the FC's answer rate is.
  - **Two parts:** the ESP sends a due status or box-list poll before RC when the value gets old (#254, merged 2026-11-27), and the FC runs the SERIAL task at 500 Hz.
  - **Bench test 2026-11-27** (props off, FC set to 500 and back to 100 the same day):

    | | 100 Hz | 500 Hz |
    |---|---|---|
    | CPU / cycle time (no ESP traffic) | 51 % / 126 µs | 51 % / 126 µs |
    | GYRO / FILTER / PID | 7968 Hz, 0 late | 7968 Hz, 0 late |
    | Requests / s (polls / s) while streaming | 51 (4.8) | 87 (37): every poll at its full rate |
    | Attitude age, max | 3,205 ms | 33 ms |
    | Status age, max | 328 ms (with #254) | 186 ms |
    | RC / s, frames replaced | 46.4, 216 | 50.0, 0 |

  - **Conditions (BrunoBMFT, 2026-11-30):** a `tasks` capture while the ESP streams (battery in, props off, safety pilot) must show no noticeably worse CPU load or gyro/PID timing than 51 % / 0 late, or the FC stays at 100. Result (2026-12-04, both rates captured the same morning with the battery in and the ESP streaming): CPU **65 % at 500 Hz against 63 % at 100 Hz**, GYRO / FILTER / PID 0 late at both, ACC / ATTITUDE late 378 / 211 at 100 Hz and 349 / 196 at 500 Hz, SERIAL 0.7 % average load. Same session at 500 Hz, with the FC up: status age at most 109 ms, attitude at most 52 ms, RC 50 a second with none replaced. The 51 % was measured on USB only (no battery, receiver off); the rise to 63–65 % and the ACC / ATTITUDE late counts are there at 100 Hz too, so they come from the battery and the receiver (RX 250 Hz, PID 52 µs instead of 39 µs), not from 500 Hz. **Condition met (BrunoBMFT on #252, 2026-12-04):** the same-session capture is the baseline. Two baselines, compare only like with like: **51 % / 0 late** (USB only, no battery, receiver off; 2026-11-25 and 2026-11-27) and **63 % / 0 late** (battery in, receiver on at 250 Hz, ESP streaming; 2026-12-04). 500 Hz adds about 2 points (65 %), with GYRO / FILTER / PID at 0 late and ACC / ATTITUDE late counts no worse. Until #278 merged, the FC stayed at 100 and matched `diff_all_2026-12-03_175812.txt`; #104 and #201 were to rely on 500 only after that. The bench step was tracked on #252.
  - **2026-12-04, set to 500 (#252, #279):** set and saved at 11:53, after #278 merged at 11:51. The config baseline is `drone/config/betaflight/2026.6.2/diff_all_2026-12-04_101445.txt` (CHANGELOG entry 2026-12-04), identical to the post-save capture `diff_all_2026-12-04_115330.txt`; the only difference from `175812` is `set serial_update_rate_hz = 500`. The load baselines above are unchanged: `tasks` after the save (USB only) shows CPU 51 % with GYRO / FILTER / PID 0 late, in line with the USB-only 51 %.
  - `override_active` with the FC's MSP OVERRIDE box (mask 8, #236): shown on 2026-12-04 at 500 Hz, ON and OFF followed the SD switch while the ESP streamed, never UNKNOWN while the FC was up (once, during the reboot that ends the `tasks` dump). At 100 Hz the same day SD was not flipped: `override` read OFF with the FC up.

## 3. Related pages

- [[ESP_to_FC]] §4, §7 · [[MSP Cheat Sheet]] · [[Betaflight Setup]] · [[ADR-010 MSP Override|ADR-010]] · [[Decision Register]]

## 4. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **SERIAL task** | Betaflight's scheduler task that reads the serial ports, MSP included; it runs `serial_update_rate_hz` times a second. |
| **`serial_update_rate_hz`** | Betaflight setting for the SERIAL task's rate: default 100, range 100–2000. Each MSP request is answered on the task's next pass. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
