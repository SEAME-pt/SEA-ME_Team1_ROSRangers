---
title: Safety Rules
type: safety
status: active
date: 2026-10-20
updated: 2026-12-16
project: SEA autonomous drone
tags:
  - safety
---

# Safety Rules (all weeks, no exceptions)

> [!danger] These rules apply to every bench session and every flight
> They implement REQ-SAF-001 (was SAF-01) to REQ-SAF-008 (was SAF-08) in [[ESP_to_FC]] §8 and [[Dev Strategy]] §22.

---

## 1. Rules

1. **Props off** for every bench test. Props go on only in the cage, for a planned flight.
2. **Antenna on the VTX before any battery** is connected, or the VTX burns out ([[2.5 Drone]]).
3. Order: USB only → battery without props → props in the cage.
4. **Safety pilot** with the RadioMaster at the cage, line of sight, with a hand on the radio, ready to flip the kill switch (SA) or the takeover switch (SD, LED on = pilot) at any moment (§3.1). SD is a 2-position switch that stays where it is put, not a held switch (updated 2026-12-09, [[ADR-010 MSP Override|ADR-010]] update 2026-12-09). The radio always wins over code.
5. **Gestures never arm or disarm.** The gesture operator is in the coding room and may not see the drone ([[ADR-015 Gesture Input Source|ADR-015]]).
6. Switch MSP Override on only when telemetry shows the ESP is `STREAMING` ([[ADR-010 MSP Override|ADR-010]]).
7. Pre-arm checklist: battery charged and inspected, props tight and in the right direction, failsafe tested today, ESP solder joints and wires inspected ([[ADR-021 Removable ESP Connector|ADR-021]], soldered directly since 2026-10-26), zone clear, nobody in the cage, **SD (takeover switch) in the pilot position, LED on**, before arming with SA (added 2026-12-09, the safety pilot's condition on #236; the radio also warns at power-on, [[ADR-010 MSP Override|ADR-010]] update 2026-12-09).
8. LiPo: charge only at the lab station/bags, never unattended, land at 3.5 V/cell.
9. ESP8266 GPIOs are 3.3 V. Feed 5 V only to the ESP **5V** pin. Never connect USB and the FC to the ESP at the same time ([[ADR-012 ESP UART Pins|ADR-012]]).
10. HIL bench: **no LiPo** connected, ever.
11. **Nothing is soldered to the FC** until the [[ESP Bench Test Plan]] Stages 1–2 and the [[ESP_to_FC]] §10 checklist have passed. (2026-10-20: the ESP was soldered on 2026-10-19 before these passed; logged as incident GitHub #69. The rule still applies to every new joint.)
12. Every crash, incident or fault goes in GitHub Issues with cause and fix (program rule; spares are limited).
13. **Transparent UART↔UDP bridge: props off only** (added 2026-10-20). A battery is allowed, because the drone needs it to power the FC and the ESP. The existing LiPo rules still apply (#2, #3, #8). Network isolation is **not a rule yet**: see §2.
14. **MSP Override is bench-only (props off) until GitHub #123 and #104 pass** (added 2026-10-20, updated 2026-10-30). The rule first said "until Betaflight 2026.6.2" ([[ADR-010 MSP Override|ADR-010]] condition 6). 2026.6.2 is installed since 2026-10-28, but the MSP budget spike (#123) and the props-off override bench test (#104) must still pass before any MSP Override flight ([[ADR-014 Betaflight Version|ADR-014]] update 2026-10-30).
    - **2026-11-06:** a throttle-only flight stage (mask 4 with ALTHOLD) was proposed on 2026-10-30 and is **on hold**. The drone does not hold its height yet (blackbox of 2026-10-29, GitHub #134), so this rule is unchanged: bench only, props off ([[ADR-010 MSP Override|ADR-010]] update 2026-11-06).
15. **Nobody flies alone** (added 2026-10-20). Nobody powers up, arms, test-runs or flies the drone alone. A pilot and at least one other person are always present ([[Team Tracks]] §2).
16. **Battery and USB together are allowed with props off** (added 2026-10-23, team decision). Some bench work needs both, for example the Betaflight Motors tab and the motor-direction tool ([[Radio Link Tests]] §3.1). Props off (#1) is the primary rule; this replaces the "never battery and USB together" warning in [[2.5 Drone]].
17. **The HIL bench may run unattended only with no FC, no LiPo and no motors** (added 2026-10-26, team decision, GitHub #61). The bench is the Pi 4 runner with the spare ESP on USB ([[HIL Runner]] §3.1). The flight unit is never connected to it. Every other bench or flight session is attended. Rule #15 covers the drone, not this bench, but #10 still applies.
18. **Hands off an armed drone** (added 2026-10-29, incident GitHub #131). Nobody touches, catches, pushes or guards an armed drone by hand, even close to the ground. Everyone except the pilot stays outside the flight area while it is armed. If the drone moves towards someone, the pilot disarms with the kill switch (SA) and the person steps back. Hands only after disarm and the props have stopped. **Updated 2026-11-06 (team decision, GitHub #161, revised after the safety pilot's review on PR #162):** with **no props on**, a second person may handle the drone while one person holds the radio with a finger on the kill switch (SA). Rule #15 still applies: at least two people watch every session, props or not. **Disarm before handling, always:** there is no exception for an armed drone.
    - **Disarmed:** the second person may touch and move the drone **only if nothing on a PC can drive the motors**: no Betaflight Motors tab or motor-direction tool open, and no ground node or MSP tool sending through the bridge (it forwards `MSP_SET_MOTOR`, which spins motors even when disarmed, #13). Otherwise the battery must be out. Hands on the frame and away from the motor bells, nothing loose (wires, cable ties, hair, sleeves) near the motors, props removed and stored before the battery goes in.
    - **Armed: hands off.** Airmode is **on** on our drone (read on 2026-11-06, [[Betaflight Setup]] §1), so once the throttle has passed about 25 % the PIDs drive the motors when the frame is tilted, even at zero throttle, until disarm. Even before that the PIDs act at zero throttle (`pid_at_min_throttle`). A bare motor bell at full speed cuts. A test that needs the drone armed reads its values without touching it; to move or tilt it, disarm first.
    - **Who arms:** only the person holding the radio, with SA (the kill switch, §3.1), and only after the second person has taken their hands off the drone. The person at the radio may be any team member: everyone did the safety induction (GitHub #13); a props-off bench session does not need the trained safety pilot (§3), **except** for tests where a PC drives the motors (next bullet). Code and gestures never arm (#5).
    - **Tests where a PC drives the motors** (MSP Override #104, the Motors tab, the motor-direction tool, `MSP_SET_MOTOR` through the bridge): the **trained safety pilot** (§3) is at the radio and watches only the drone, ready to flip the kill switch (SA) or the takeover switch (SD) (#4), and a second person runs the laptop. Nobody touches the drone during the test. **Updated 2026-12-09:** the takeover switch is mapped (SD on CH8/AUX4, 2026-12-02). Its readback passed props off with no motors driven (`override_active` 2026-12-04, `MSP_RC` 2026-12-09). The props-off test of takeover while the ESP misbehaves (crashed, flooding, rebooting; REQ-SAF-005) is still open in #104 (§3.1). MSP Override motor tests start only when the safety pilot approves them on #104.
    - **Why the cause of incident #131 does not apply (2026-11-06):** #131 was a hand guarding a drone with **props spinning**, which produce thrust and cut. With props off there is no thrust, and the motor-bell risk is covered by "disarmed, and nothing on a PC can drive the motors". With props on, this rule is unchanged.
19. **Height limit: 1 m above take-off for the first flights, then 1.5 m** (added 2026-11-06; team decision of 2026-10-29, after incident GitHub #131, recorded on #131 on 2026-11-06; see also #126). The limit moves to 1.5 m only after the team approves it. Nothing on the drone measures height reliably today (the barometer drifts, [[Height Sensor Study]] §1), and no one on the team has the piloting experience to hold a height by hand reliably, so the pilot's eye alone is **not enough**. Until a height sensor is fitted, every flight also needs all of these:
    - a **visible 1 m marker** (pole or tape) next to the flight area;
    - the **second person** (#15) calls the height out loud and calls "**disarm**" when the drone reaches the marker; the pilot then disarms with SA;
    - **ALTHOLD only from a steady hover** (as in GitHub #134), never engaged during a climb;
    - the **60 % throttle limit** stays in the Betaflight config (`throttle_limit_percent = 60`, `drone/config/betaflight/2026.6.2/`).

    Fly low, short and away from anything overhead. A height sensor is proposed ([[ADR-016 Flow Sensor Path|ADR-016]] update 2026-11-06).
20. **USB: unplug by the plug, with strain relief** (added 2026-11-27, prevention from incident GitHub #184, where the FC USB connector was torn off the board while unplugging; the FC was replaced, #189). Applies to the FC USB on the drone, and to any USB board on the bench (for example the spare ESP). The drone's ESP never has USB plugged in while it is wired to the FC (#9).
    - **Strain relief:** tape or tie the USB cable to the frame or the bench before the session, so a pulled or snagged cable loads the tape, not the connector.
    - **Unplug** by holding the plug, never the cable. Pull straight out, never at an angle, and hold the board or frame with the other hand.
    - **With props on, no USB cable is plugged in** (new with this rule; #3 and #16 already keep USB to the props-off stages). **With props off**, the drone may be held and moved with USB plugged in, for example for sensor checks (#108, #200): the cable has slack and is taped to the frame, the person holding the drone keeps the cable in the same hand or next to it, and nobody walks between the drone and the PC. Holding it follows #18: disarmed, and nothing on the PC can drive the motors (no Motors tab, motor-direction tool or MSP through the bridge; the Sensors tab is fine).
    - **Inspect** the USB connector and its solder joints before a session that uses USB. A loose connector or a cracked joint: stop, and file it (rule #12).
21. **No props-on flight until the flight cage is in the lab** (added 2026-11-27; team decision of 2026-11-26, GitHub #239). The netted cage the facilitators are buying replaces today's clear area (glossary "Cage"). Until it is delivered and set up, all drone work is **props off on the bench**, and every flight issue waits for #239 (#134, #201, #240). The glossary and the session rules inside the net are updated when the cage arrives (#239).

---

## 2. Open items (not rules yet)

- **Network isolation for the bridge (open, 2026-10-20).** Whether bridge tests need an isolated network is still being tested. The shared SEAME Wi-Fi is under evaluation. Tracked in [[Open Questions]]. Until the team decides, treat the bridge as props-off only (#13).
- ~~**Height limit and overhead clearance (open, 2026-10-29).**~~ **Closed 2026-11-06:** the team decided the limit on 2026-10-29 (rule #19). The flight area has no roof; on 2026-10-28 the drone climbed into a steel ceiling beam at about 2 m (incident #126). Flights stay away from beams and anything else overhead.
- ~~**Conflict between #13 and #10 (open, 2026-10-20).**~~ **Closed 2026-10-26.** The HIL scope decision (GitHub #61, [[ADR-020 HIL Runner|ADR-020]]) keeps the flight unit off the HIL bench, so bridge tests with a battery (#13) never run there. #10 stands unchanged: no battery on the HIL bench.

## 3. Safety roles

- **Safety pilot:** ~~BrunoBMFT. **One trained safety pilot is enough** (team decision 2026-10-23).~~ Replaced by the update below.
- **Update 2026-12-16 (hardware owner ThiagoTEP, #236, PR #320):** there is no fixed official safety pilot. The drone flies only from the PC (no radio flights), so the person at the radio arms with SA, disarms with SA and takes over with SD. Any of the 4 team members can be that person; all did the safety induction (GitHub #13). The rest of the rules (two people per session, hands off an armed drone) stay. The safety induction is done (GitHub #13, closed). The second person is **rotated** among team members per session, so no fixed name ([[Team Tracks]] §2, rule #15).

### 3.1 Stops and switches (team definitions, 2026-10-23)

| Term | What it does | Where |
|---|---|---|
| **Kill switch** | SA on the RadioMaster, which is also the ARM switch. Releasing it disarms and stops the motors. | Tested on the bench 2026-10-22 ([[Radio Link Tests]] RL-12), REQ-SAF-022 |
| **Takeover switch** | The MSP Override switch. Turning it off ends ground control: from then until it is turned on again, the drone takes commands only from the radio. **SD on the RadioMaster, a 2-position switch on CH8 (AUX4): LED on = pilot**, MSP Override off, radio only; LED off = ground control may run (team 2026-12-02, safety pilot 2026-12-03). The radio warns at power-on unless SD is in the pilot position. With mask 8 the throttle stays with the pilot; the throttle stage waits for #134 and #200. Bench status: readback passed props off (`override_active` 2026-12-04, `MSP_RC` and the start-up warning 2026-12-09); takeover while the ESP misbehaves is still open. Test props-off before any override flight (#104). | [[ADR-010 MSP Override\|ADR-010]] (updates 2026-10-23, 2026-11-24 and 2026-12-09), GitHub #236, #104, REQ-SAF-002, REQ-SAF-005 |
| **E-stop** | Emergency stop: when something fails, the drone is brought to a safe stop, in the air or on the ground. The faults it must cover are in [[Testing Strategy]] §2. | REQ-SAF-021, Module 1 demo |

## 4. Related pages

- [[Radio Link Tests]] · [[Battery Log]] · [[ADR-004 ESP Failsafe|ADR-004]] · [[ADR-010 MSP Override|ADR-010]] · [[ADR-023 ELRS Firmware Version and Regulatory Domain|ADR-023]] · [[ADR-024 OTA Firmware Updates|ADR-024]]

---

## 5. Glossary

| Term | Meaning |
| --- | --- |
| **ADR** | Architecture Decision Record: a documented decision and its rationale. |
| **ESP8266** | The Wi-Fi microcontroller of the drone's ESP module (an ESP-12F). It bridges the ground PC to the FC over UART4. |
| **Bench work** | Work on the drone outside a flight: props off, on a table or stand. Includes arming from the radio, reading telemetry and flashing; tests where code drives the motors need the person at the radio to watch only the drone (#18). |
| **Failsafe** | An automatic safe response when control, communication, or a sensor fails. |
| **Motor bell** | The rotating outer part of a brushless motor. With no props it spins freely and accelerates fast for the same throttle, and can cut or catch fingers, hair and wires. |
| **Airmode** | Betaflight mode that keeps stabilising at zero throttle, so the motors can speed up above idle when the frame is tilted. On on this drone: a default feature, no switch needed (read 2026-11-06). |
| **FC** | Flight Controller: on this project the OddityRC F7 AIO (STM32F722, Betaflight target `ODDITYRCF7AIO`) of the 2.5" drone. It stabilises the aircraft and takes MSP from the ESP on UART4. |
| **HIL** | Hardware-in-the-Loop: testing that connects real or emulated hardware to a simulator. |
| **MSP** | MultiWii Serial Protocol, used for communication with Betaflight flight controllers. |
| **Telemetry** | Periodic data sent from a system to report state, measurements, or health. |
| **UART** | Universal Asynchronous Receiver/Transmitter: an asynchronous serial interface. |
| **VTX** | Video transmitter: hardware that sends the aircraft video feed. |
| **LiPo** | Lithium-polymer battery: the 4S flight pack. Handle it by the rules in Safety Rules. |
| **Bridge** | The transparent UART↔UDP bridge: the ESP forwards bytes between the FC UART and the ground over Wi-Fi without parsing them. |
| **USB** | Universal Serial Bus: used to flash the ESP and to power or configure the FC from a PC. |
| **Strain relief** | Tape or a cable tie that holds a cable to the frame or the bench, so a pull or snag loads the tape and not the connector's solder joints (rule #20, incident #184). |
| **REQ-SAF-001 to 008** | Safety requirements (old IDs SAF-01 to SAF-08) defined in ESP_to_FC §8 and registered in [[Requirements]]: independent ELRS path, pilot takeover, no arming from code. |
| **Cage** | Not a physical cage: a clear area in the lab with at least 1.20 m to any obstacle on every side, and no net or roof. Flights happen only there. (Corrected 2026-10-29: earlier pages said "netted cage", #126.) |
| **ELRS** | ExpressLRS: the open-source radio-control link between the RadioMaster Pocket and the BETAFPV Nano receiver on the drone. |
| **ESP** | The ESP-12F module (ESP8266) on the drone: the Wi-Fi bridge between the ground PC and the FC, wired to FC UART4. |
| **MSP Override** | Betaflight feature that lets MSP supply the values of selected RC channels, while ELRS stays the primary receiver (ADR-010). |
| **Props off** | Propellers physically removed. Required for every bench test ([[Safety Rules]] #1). |
| **Safety pilot** | The trained person at the cage with the RadioMaster and line of sight. The radio always wins over code. |
| **STREAMING** | ESP link state in which ground setpoints are being forwarded to the FC ([[ESP Link State Machine]]). |
