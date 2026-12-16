# Scripts: flight controller, ESP and transparent bridge

For the full execution-order walkthrough, see
[EXECUTION_GUIDE.md](./EXECUTION_GUIDE.md).
For the complete command catalog, see [COMMANDS.md](./COMMANDS.md).

## One command interface

The recommended way to navigate the scripts is the unified interface:

```bash
python3 drone/tools/bench/seame.py
```

This opens an interactive menu. For copy/paste and automation, provide the
command directly:

```bash
python3 drone/tools/bench/seame.py list
python3 drone/tools/bench/seame.py network connect
python3 drone/tools/bench/seame.py msp info
python3 drone/tools/bench/seame.py test list
```

> [!warning] The ESP is soldered to the FC
> Never plug in the ESP's USB. The ESP stays in the production scenario
> (`seame-drone-0850`). `seame.py` refuses the commands that need the ESP on USB
> (`esp ...`, `network setup`, `msp cycle1a`, ...) unless `--esp-on-usb` comes
> first. See [COMMANDS.md](./COMMANDS.md).

The original specialist scripts remain available, so existing commands do not
need to change.

Two network scenarios, one script each. Both configure the ESP **and** this PC
automatically; `setup` needs the ESP on its own USB, so it was done before soldering.

| Scenario | Script | Network | Laptop internet | Use |
|---|---|---|---|---|
| **Test** | `setup_test.py` | ESP joins **SEAME** as a station (DHCP) | kept | bench work, props off, every day |
| **Production** | `setup_production.py` | ESP creates its own **WPA2** network `seame-drone-xxxx` | lost while connected | cage tests and flights |

| Script | What it does | Changes hardware? |
|---|---|---|
| `seame.py` | Interactive and direct command interface for all script groups | Depends on selected command |
| `setup_test.py` | `setup`, `status` | ESP settings |
| `setup_production.py` | `setup`, `connect`, `disconnect`, `status`, `reboot-test` | ESP settings, a NetworkManager profile |
| `msp_check.py` | `info`, `ping`, `attitude`, `rc`, `link-watch`, `status-watch`: to the active scenario, or `--usb`; `cycle1a`, `fake-fc`, `usb-relay` need the ESP on USB | Read-only MSP, except `rc-order --write` |
| `fc_cli.py` | Betaflight CLI: `dump`, `run`, `reboot`, `compare-diffs`, `enable-esp-uart`, `backup-firmware` | Only with `--write` (a `diff all` is saved first); leaving the CLI reboots the FC |
| `esp_at.py` | Manual AT work: `query`, `backup`, `exit-bridge`, `restore`, `raw` | `exit-bridge`, `restore`, `raw` |
| `bridge_config.py` | Library used by the scripts | – |
| [`msp.py`](../drone/ground/src/flight_interface/flight_interface/flight_interface/msp.py) | MSP library used by the scripts, in the `flight_interface` ROS 2 package (#96) | – |

Local state lives in `~/.config/seame-drone/` (outside Git): `bridge.json` (active scenario, addresses)
and `secrets.json` (Wi-Fi passwords, mode 600). `msp_check.py` reads the active scenario by itself.

## Setup (once per laptop)

```bash
cd SeameProject
python3 -m venv .venv && . .venv/bin/activate
pip install -r drone/tools/bench/requirements.txt
sudo usermod -aG dialout $USER      # serial ports; log out and in again
sudo apt install dfu-util           # only for fc_cli.py backup-firmware
pytest drone/tests/tools                # unit tests, no hardware needed
```

## Safety rules

- **Props off.** With the ESP soldered to the FC, connect the battery for anything that uses the ESP: the FC USB alone does not power it (#164). Tools that only talk to the FC over its USB work without the battery.
- **Never connect the ESP USB and the FC to the ESP TX/RX at the same time.** The USB-serial chip shares those pins.
- **The bridge has no authentication.** In the test scenario anybody on SEAME can send packets to it:
  bench only, props off. Flights only in the production scenario, and the long-term answer is ADR-007 (HMAC, sessions).
- **Backups and secrets never go in Git.** They live in `~/Projects/SEAME/backups/` and `~/.config/seame-drone/`.

## Test cycles

```text
Test:        PC (SEAME, DHCP) ──UDP 5760── ESP (SEAME, DHCP)  ──UART 115200── FC UART4 (MSP)
Production:  PC 192.168.4.2   ──UDP 5760── ESP AP 192.168.4.1 ──UART 115200── FC UART4 (MSP)
```

### Cycle 0 · Baseline over USB (no ESP)

```bash
python3 drone/tools/bench/fc_cli.py dump
python3 drone/tools/bench/msp_check.py --usb info
python3 drone/tools/bench/msp_check.py --usb ping -n 500 --csv baseline_usb.csv
```

### Cycle 1a · Bridge without the drone

ESP on its USB, FC **not** wired to it. The PC plays the FC on the ESP USB port.

```bash
python3 drone/tools/bench/setup_test.py                     # asks the SEAME Wi-Fi password once
python3 drone/tools/bench/msp_check.py cycle1a --csv cycle1a_test.csv
```

Pass: `Cycle 1a PASS` (≤ 1 % loss at 50 Hz, no bad checksums). Optional: repeat with `setup_production.py`,
`setup_production.py connect`, `msp_check.py cycle1a`, then `setup_production.py disconnect`.

### Cycle 1b · Bridge with the flight controller (props off, battery connected)

Before: instructor OK for soldering on the lab drone, `ESP_to_FC` §10 checks done (T4/R4 continuity, no shorts, 5 V rail).

1. ESP on USB: `python3 drone/tools/bench/setup_test.py` (refreshes the PC address).
2. `python3 drone/tools/bench/fc_cli.py --write enable-esp-uart` (UART4 = MSP 115200).
3. Unplug the ESP USB. Wire FC **T4 → RX**, **R4 → TX**, **5V → 5V**, **GND → G**.
4. Connect the battery (props off): the FC USB alone does not power the ESP (#164). The ESP boots straight into the bridge.
5. `python3 drone/tools/bench/msp_check.py info` → API 1.46, BTFL 4.5.1.
6. `python3 drone/tools/bench/msp_check.py ping -n 1000 --csv cycle1b_test.csv`
7. `python3 drone/tools/bench/msp_check.py attitude` and tilt the drone by hand.

### Cycle 2 · Gateway session and fault injection (#102, props off, battery connected)

The gateway firmware (env `esp` / `esp_ota`, the default since #106) has no 5760 bridge: it speaks Protocol Spec v0 on 5759. `ground_link.py` is the bench ground for it, and the tool for the Sprint 2 demo (ESP-S2-08).

```bash
python3 drone/tools/bench/ground_link.py --gen-psk   # once: PSK in ~/.config/seame-drone/secrets.json
make -C drone/ground psk-file              # the PSK alone in psk.json, for the flight_interface container
# build and flash esp_ota (the gateway) with that PSK (drone/firmware/esp8266/README.md, "Gateway")
python3 drone/tools/bench/seame.py network connect   # join the drone's network
python3 drone/tools/bench/ground_link.py             # session, 50 Hz SETPOINT, STATE twice a second
```

Then type a key and Enter: `a` ARM, `m 300` move (roll 300), `n` neutral, `g` garbage, `h` replayed HELLO, `s` stop UDP (link loss, prints the failsafe time), `u` UDP on, `r` RESUME, `c 40` CONFIG_GET, `k` kill without BYE, `q` BYE and quit.

If the Wi-Fi drops, the tool shows `no STATE for N s`. Once the drone is reachable again, it opens a new session by itself with neutral sticks (also when STATE is back but TCP is gone and the drone is not STREAMING); type `a` to ARM again.

Two people, props off, a finger on SA (Safety Rules #15, #18). The tool sends ARM only when you type `a` (REQ-SAF-023). The override mask is 8 (yaw only) until #104.

### Sensor check before flight: `sensor_dash.py` (#236, props off)

```bash
python3 drone/tools/bench/sensor_dash.py            # FC on USB, page on http://127.0.0.1:8090
```

Read-only MSP over the FC USB (no ESP, no Wi-Fi, nothing written to the FC). The page (`dashboard.html`) draws the drone with its attitude and a bar on each motor, the MTF-02P height and the FC estimate, the battery (yellow at 14.5 V, red at 14.2 V, 3.5 V/cell floor at 14.0 V), the radio switches as the FC sees them, the age and rate of every value, and a checklist for the hand tests (tilt, turn, lift, switches, battery). A CSV row every 0.1 s goes to `results/sensor_dash_<date>_<time>.csv`. Optical flow and raw gyro/accelerometer are not read yet.

### Cycle 3 · PC take-off and hold: `pc_hold.py` (#236, props off first)

With SD at ground control (radio LED off) the PC flies the throttle: `t` raises the FC's altitude target at 20 cm/s with Betaflight ALTHOLD + POS HOLD on (SETPOINT.flags HOLD); when the rangefinder reads the goal (default 1.0 m, max 1.5 m), the stick goes to centre, Betaflight holds the height, and after `--hold-s` the PC lands by itself. SA stays on the radio. Needs the gateway with mask 111 and FC_TELEMETRY (spec v1.7), and the FC mask 111.

**Props off on the bench first**: the drone lifted by hand, the FC not on USB, everything read over Wi-Fi. Two people, a finger on SA.

```bash
python3 drone/tools/bench/seame.py network connect   # join the drone's network
python3 drone/tools/bench/pc_hold.py --fc-diff drone/config/betaflight/2026.6.2/diff_all_<date>_<time>.txt   # confirm with yes; session, 50 Hz SETPOINT, live page
```

Open http://127.0.0.1:8080 (this PC only): height, target, modes, SD/SA, what the PC sends next to what the FC uses, motors, battery, link. Keys (type, then Enter): `a` ARM (the operator only, REQ-SAF-023), `t [M]` take off, `h` hold (refused in idle, on the ground), `l` land, `k` stop sending (the ESP's link failsafe: with HOLD on it holds until the pilot takes over with SD), `q` quit. The page has the same commands as buttons at the top (`a`, `t 1.0`, `h`, `l`, `k`; `q` stays on the keyboard), with the program's last answer under them: keys typed while the browser has the focus go to the browser, not to the program. The buttons POST to `/cmd` with an `X-PC-Hold` header, so another web page cannot send them. `t` works only from the ground: it turns ALTHOLD on, waits up to 1 s for the FC to report it, climbs at 20 cm/s, holds `--hold-s` (60 s), then lands at 20 cm/s to 2 cm and goes to LANDED: the land stick with HOLD on until the pilot disarms with SA. While the FC is armed, or its armed state is not known for sure (FC_HEALTH), the PC never sends throttle low by itself (2026-12-16, ADR-010); the only exception is idle on the floor before the first `t` of an arm whose disarm the PC saw (the pre-flight latch). `k` and `q` while armed need a second press within 3 s. The sticks come from the FC's `diff all`: `--fc-diff` is required, checked (full file, approved envelope, `altitude_source = RANGEFINDER_ONLY`, a mask with throttle and AUX3, `debug_mode = AUTOPILOT_ALTITUDE`, `serial_update_rate_hz` 500) and confirmed with `yes` at start, and must be the dump taken after the FC's last change. `t` is refused unless the FC is armed by SA, the override is active, the rangefinder reads 1–5 cm, the FC altitude is within 5 cm of 0, the FC no longer reports ALTHOLD, the battery is above `--min-battery` (14.0 V), and the pre-flight latch is set (disarm and arm again after any flight). If FC_TELEMETRY stops for 0.5 s, the readings are gone for 0.3 s, the height stops rising, or a time limit passes, the climb stops (throttle centre, HOLD on). While the PC flies (override on), ALTHOLD lost in the air or a settings mismatch (the drone above 60 cm/s, or the FC target above 40 cm/s, 2 messages in a row) raises a red alarm: the pilot takes over with SD. So does a wrong FC altitude (with AUTOPILOT_ALTITUDE, the FC target and altitude more than 60 cm apart for 0.3 s: a false reading or a fall). A mismatch or a wrong FC altitude stays until the program is restarted and refuses `t` and `l`. Ground or air is one decision taken on evidence only (disarmed, or 1–5 cm for 1 s after coming down from 20 cm or less: ground; 3 readings above 10 cm over 0.3 s, or the PC's lift-off: air); a jump from 1 m to a low reading is not the ground, and a landing ends only after the drone came down and with the FC target down; a floor reading counts as the ground only with an FC target that the same ALTHOLD held above 20 cm and brought down (otherwise, after a flight, only a disarm with SA ends the hold; at the start, or in a hold never seen in the air, 1 s of floor readings with the FC altitude about 0, no FC target up and no alarm also gives LANDED), and "ground" now means LANDED, never a throttle cut, and `l` is refused when it is "air" but reads the floor. If the pilot takes over and flips SD back in the air, the PC holds there and, for an interrupted PC flight, lands by itself `--hold-s` later (`h` cancels that). SD back on the ground with a floor run of 1 s: LANDED; without a floor reading: hold until it reads the floor. Holding near the floor without a confirmed floor shows a notice: disarm with SA if it is on the floor. Messages also go to `results/pc_hold_<date>_<time>.log`. At start and after a new session the program holds until telemetry shows where the drone is (disarmed for sure: idle; armed on the floor: LANDED), so a new `a` never cuts the throttle. A CSV row every 0.1 s goes to `results/pc_hold_<date>_<time>.csv`. Details: [COMMANDS.md](./COMMANDS.md).

### When something does not answer

| Symptom | Check |
|---|---|
| `setup_test.py` cannot ping the ESP | SEAME may isolate clients: use the production scenario |
| `msp_check.py` gets no answers in the test scenario | `setup_test.py status`: if this PC has a new IP, run `setup_test.py` again (ESP on USB) |
| `esp_at.py query` gets no `OK` | The ESP is in transparent mode: `esp_at.py exit-bridge` |
| Production: no network `seame-drone-xxxx` | The ESP needs power; wait 5 s after boot; `setup_production.py connect` again |

### Undo

```bash
python3 drone/tools/bench/setup_production.py disconnect   # back to SEAME
python3 drone/tools/bench/esp_at.py exit-bridge            # ESP back to AT mode (ESP on USB, FC wires off)
python3 drone/tools/bench/esp_at.py restore                # factory AT settings
```
