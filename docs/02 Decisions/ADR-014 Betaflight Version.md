---
title: ADR-014 — Upgrade Betaflight to 2026.6.2
type: adr
status: accepted
date: 2026-10-12
updated: 2026-12-15
project: SEA autonomous drone
aliases:
  - D14
  - D14 Betaflight Version
tags:
  - adr
  - betaflight
  - safety
---

# ADR-014 — Upgrade Betaflight to 2026.6.2

> [!success] Status: ACCEPTED: **YES, upgrade** (team, 2026-10-12). Instructors gave permission to reflash (2026-10-14).
> Mitigates **FC-11** in [[ESP_to_FC]].

## 1. Context

- Installed: Betaflight **4.5.1** (17 Oct 2024), MSP API **1.46** ([[2.5 Drone]]).
- 4.5.1 MSP Override has **no staleness guard** ([[ADR-010 MSP Override|ADR-010]]).
- The latest release is **2026.6.2**. Its MSP Override has a 300 ms per-channel freshness guard (first in 2026.6.0, absent in 4.5.5 and 2025.12.5).
- 2026.6.x also has ALTHOLD and POS HOLD, but they are **not default** in cloud builds for 512 KB-flash MCUs like our F722.
- 2026.6.2 **SITL builds and answers MSP over TCP** (verified). 4.5.1 SITL does not link out of the box.

> [!note] Barometer (updated 2026-10-14)
> The DPS310 **is detected**: `status` on 2026-10-13 and 2026-10-14 shows `I2C:1`, `BARO=DPS310`, 0 I2C errors, and the Sensors tab altitude responds to height changes ([[2.5 Drone]]). The earlier `I2C:0` reading is superseded. Whether ALTHOLD fits the 2026.6.2 cloud build is still open.

## 2. Decision

Upgrade to **2026.6.2** in week 2 of Module 1. Do it after a recorded 4.5.1 baseline flight and **before any MSP Override flight**.

### Update 2026-10-23: timing

The upgrade follows the recorded 4.5.1 failsafe test (done 2026-10-22, GitHub #22) and the baseline hover (GitHub #23). If the hover is late, the upgrade may slip to Study Plan week 3 (from 2026-11-02). The rule is unchanged: **no MSP Override flight before the upgrade**.

### Update 2026-10-30: upgrade done on 2026-10-28

- The FC runs **2026.6.2** since 2026-10-28 (cloud build, full chip erase, settings re-entered by hand). Configuration and changes: `drone/config/betaflight/2026.6.2/` and its CHANGELOG.
- **ALTHOLD fits:** the build with Altitude Hold and Position Hold is 408 935 bytes. This closes the open point in §1. ALTHOLD is on SC (AUX3) and has been flown in the lab area. With the baro uncovered under the props it is not reliable yet (CHANGELOG, blackbox findings).
- **The 4.5.1 hover baseline was not recorded.** The attempt on 2026-10-28 ended in GitHub #126, and the upgrade went ahead without it. The last 4.5.1 configuration is `drone/config/betaflight/4.5.1/diff_all_2026-10-28_before_upgrade.txt`. #23 has to be redone on 2026.6.2.
- Settings renamed in 2026.6: `d_min_X` → `d_X`, the old `d_X` → `d_max_X`, `dshot_idle_value` → `motor_idle`. The board needed `align_board_roll = 180`.
- **Unchanged:** MSP Override is still bench-only until #123 and #104 pass ([[Safety Rules]] #13, #14, [[ADR-010 MSP Override|ADR-010]]).

### Update 2026-11-12: SITL boot race in CI

Betaflight 2026.6.2 SITL sometimes never accepts on TCP 5761 at boot: its TCP thread drops the UART listener (upstream [betaflight PR #15840](https://github.com/betaflight/betaflight/pull/15840), unmerged; GitHub #181). The `betaflight-sitl` job in `ci.yaml` boots SITL again, at most 3 times. **At the next Betaflight upgrade, check whether that fix is in and remove the reboot loop.**

### Update 2026-12-15: SITL is built with a one-line scheduler fix

After the OS pauses SITL for more than 1 ms, stock 2026.6.2 can stop its gyro and RX tasks, with no fixed limit (over 2 s seen locally), while MSP still answers. This reproduces locally the random `betaflight-sitl` failures of GitHub #328; the failed CI runs kept no CSV or trace to confirm it. CI and `make test-sitl` apply `drone/tests/sitl/betaflight-sched.patch` before the build ([[Testing Strategy]] §4). **The drone's firmware is not changed: it stays the 2026.6.2 release.** At the next Betaflight upgrade, check whether upstream has fixed it and remove the patch.

## 3. Consequences

| Cost | Mitigation |
|---|---|
| A 4.5 `diff all` cannot be pasted into 2026.6 | Re-enter the configuration by hand, using the old diff as a checklist ([[Betaflight Setup]]) |
| Tune and filters may differ | Hover test + blackbox log before any autonomy |
| ALTHOLD may not fit the cloud build, or the baro may be missing | Fly without it. Throttle stays with the pilot (mask 11). |
| Lab hardware rules | Reflash permission granted (2026-10-14, [[Open Questions]]) |

If permission is refused: stay on 4.5.1, use masks 8/11 only, the ESP streams neutral values forever in failsafe, and override is only switched on when the ESP shows `STREAMING`.

## 4. Related pages

- [[Betaflight Setup]] · [[Verified Facts and Sources]] · [[Decision Register]]

## 5. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **API** | Application Programming Interface: a defined way for software components to communicate. |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **TCP** | Transmission Control Protocol: reliable, ordered, connection-oriented transport. |
| **SITL** | Software In The Loop: the flight code runs on the PC against a simulator. |
| **Gyro period** | The time between two runs of Betaflight's gyro task: 1 ms in SITL. The scheduler times every other task around it. |
| **OD-xx / FC-xx / TF-xx** | Open-decision IDs in PC_to_ESP, ESP_to_FC and ThoneFlow. The Decision Register shows which ADR resolves each one. |
| **Betaflight** | The open-source FC firmware on the drone: 2026.6.2 installed since 2026-10-28, 4.5.1 before (ADR-014). |
| **ALTHOLD** | Betaflight altitude-hold mode that uses the barometer. Only in 2026.6.x builds, and not default on 512 KB F7 targets. Our cloud build includes it (2026-10-28, ADR-014). |
| **diff all** | Betaflight CLI command that prints every setting changed from default. Baselines are in `drone/config/betaflight/`. |
| **MSP Override** | Betaflight feature that lets MSP supply the values of selected RC channels, while ELRS stays the primary receiver (ADR-010). |
