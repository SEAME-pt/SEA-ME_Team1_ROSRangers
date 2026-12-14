# SEA:ME script commands

> [!warning] The ESP is soldered to the FC (UART4)
> Never plug in the ESP's USB: its USB chip and the FC T4 pin would both drive the
> ESP RX line (ADR-012). Every command that needs the ESP on USB (`esp ...`,
> `network setup`, `network reboot-test`, `msp cycle1a`, `msp fake-fc`,
> `msp usb-relay`, `msp ping --loopback`) is refused by `seame.py` unless
> `--esp-on-usb` comes first. Use it only with a written, reviewed procedure
> (e.g. flashing the custom firmware). The sections marked *ESP on USB* below
> describe the Stage 1 work done before soldering.

Use [`seame.py`](./seame.py) as the single entry point. Run it without arguments
for the menu:

```bash
python3 drone/tools/bench/seame.py
```

```text
SEA:ME drone. The ESP is soldered to the FC: never plug in the ESP USB.
  1) Drone Wi-Fi: connect, disconnect, status
  2) Read the FC: info, attitude, RC, latency
  3) FC over USB: CLI dump, compare, reboot, status watch
  4) Bench tests (ESP Bench Test Plan, Stage 2)
  b) Back    q) Quit
```

- **Read the FC** asks once whether to go through the ESP (drone Wi-Fi) or the
  FC USB cable, then offers info, attitude, RC channels, latency (`ping --stream`)
  and link watch. Everything there is read-only.
- **FC over USB** holds the Betaflight CLI tools and `status-watch`. The menu
  only runs read-only CLI commands; writes need the direct command with `--write`.
- **Bench tests** are guided runs of the Stage 2 tests (see
  [ESP Bench Test Plan commands](#esp-bench-test-plan-commands)).

Type `b` to go back and `q` to quit. Ctrl+C stops the running command
(`attitude`, `rc`, `link-watch`, ...) and returns to the menu. The output stays
visible until you press Enter.

Every menu entry is also a direct command, for copy/paste and automation:

```bash
python3 drone/tools/bench/seame.py network connect           # `network` = the drone AP
python3 drone/tools/bench/seame.py msp info                  # through the ESP
python3 drone/tools/bench/seame.py msp attitude --usb        # over the FC USB
python3 drone/tools/bench/seame.py fc dump
python3 drone/tools/bench/seame.py test list                 # the guided bench tests
python3 drone/tools/bench/seame.py test s2-01
```

The interface dispatches to the specialist scripts. `<group> --help` lists all
their options. MSP global options (`--usb`, `--timeout`, `--esp`, `--fc-port`)
can go before or after the subcommand.

## MSP latency and loss options

The most useful bridge test is:

```bash
python3 drone/tools/bench/seame.py msp ping -n 30000 --rate 50 --timeout 0.5 \
  --csv bridge_10min.csv
```

This sends 30,000 read-only `MSP_API_VERSION` requests at 50 requests per
second, which is approximately 10 minutes. Each request waits up to 0.5
seconds for a matching response.

### Options available for `msp ping`

| Option | Meaning | Default |
|---|---|---|
| `-n N` | Number of requests to send. | `100` |
| `--rate HZ` | Request rate in requests per second. Use `0` for maximum speed. | `50` |
| `--timeout SECONDS` | Maximum time to wait for each response. | `0.5` seconds |
| `--csv FILE` | Save detailed request data and an analytics CSV. | Not saved |
| `--quiet` | Hide periodic progress messages. | Off |
| `--trace` | Print raw MSP frames sent and received. | Off |

The shared MSP options are:

| Option | Meaning | Default |
|---|---|---|
| `--usb` | Use the FC directly over USB instead of the ESP bridge. | Off |
| `--fc-port PORT` | Manually select the FC USB serial port. | Auto-detect |
| `--esp IP` | Override the ESP IP from the saved scenario. | Saved profile |
| `--esp-port-usb PORT` | Select the ESP USB port for `cycle1a` or `fake-fc`. | Auto-detect |

The options can be placed before or after the MSP subcommand when using
`seame.py`:

```bash
# Shared option before the subcommand
python3 drone/tools/bench/seame.py msp --timeout 1 ping -n 30000 --rate 50

# Equivalent form, easier to read
python3 drone/tools/bench/seame.py msp ping -n 30000 --rate 50 --timeout 1
```

### Examples

```bash
# Quick test: 100 requests at 50 Hz (about 2 seconds)
python3 drone/tools/bench/seame.py msp ping

# One-minute test: 3,000 requests at 50 Hz
python3 drone/tools/bench/seame.py msp ping -n 3000 --rate 50 --csv bridge_1min.csv

# Ten-minute test: 30,000 requests at 50 Hz
python3 drone/tools/bench/seame.py msp ping -n 30000 --rate 50 --csv bridge_10min.csv

# Ten-minute test with a 1-second response timeout
python3 drone/tools/bench/seame.py msp ping -n 30000 --rate 50 --timeout 1 \
  --csv bridge_10min_timeout_1s.csv

# Five low-rate requests with raw frame output
python3 drone/tools/bench/seame.py msp ping -n 5 --rate 1 --trace
```

The printed `lost` value means requests without a matching response before
the timeout. When `--csv FILE` is used, two files are created:

- `FILE`: raw request data with `request`, `status`, and `rtt_ms` columns.
  Every attempted request appears, including `status=timeout` rows.
- `FILE` with `_analytics` before the extension: summary metrics matching the
  terminal output, including request count, answers, loss percentage, bad
  checksums, minimum, mean, median, p95, p99, maximum, and standard deviation.

For example:

```text
results/bridge_10min.csv
results/bridge_10min_analytics.csv
```

The raw file is useful for finding when timeouts occurred. The analytics file
is the one to use for a report or comparison between tests.

When using `seame.py`, CSV output paths are normalized as follows:

- A filename such as `--csv bridge_10min.csv` is saved under `results/`.
- A path containing a folder, such as `--csv logs/bridge.csv`, is preserved.
- Missing folders are created automatically.

## Other command options

The menu uses the defaults. Use the direct command form when you need to change
one of these values. The exact options are listed below.

### Network: test scenario (setup: ESP on USB)

`setup` needs `--esp-on-usb` first. With the ESP soldered it stays in the
production scenario.

```bash
python3 drone/tools/bench/seame.py network test setup [--port PORT] \
  [--ssid SSID] [--ask-password]
```

| Option | Meaning | Default |
|---|---|---|
| `--port PORT` | ESP USB serial port. | Auto-detect |
| `--ssid SSID` | Wi-Fi network the ESP should join. | `SEAME` |
| `--ask-password` | Ask for the Wi-Fi password again instead of using the stored one. | Off |

Examples:

```bash
# Use the default SEAME network and stored password
python3 drone/tools/bench/seame.py network test setup

# Join another Wi-Fi network
python3 drone/tools/bench/seame.py network test setup --ssid MyNetwork

# Ask for the password again
python3 drone/tools/bench/seame.py network test setup --ask-password
```

`network test status` has no additional options. It reads the saved profile
from `~/.config/seame-drone/bridge.json` and checks reachability.

### Network: production scenario

Day to day you only need `connect`, `disconnect` and `status`; `network` alone
means this scenario (`seame.py network connect`). `setup` and `reboot-test` need
the ESP on USB, so `--esp-on-usb` first.

```bash
python3 drone/tools/bench/seame.py network production setup [--port PORT] \
  [--ssid SSID] [--channel 1-13] [--max-clients 1-4] [--ask-password]
```

| Option | Meaning | Default |
|---|---|---|
| `--port PORT` | ESP USB serial port. | Auto-detect |
| `--ssid SSID` | Name of the ESP access point. | `seame-drone-<last 4 MAC digits>` |
| `--channel 1-13` | Wi-Fi channel used by the access point. | `6` |
| `--max-clients 1-4` | Maximum number of connected clients. | `1` |
| `--ask-password` | Choose a new access-point password. | Off |

Examples:

```bash
# Default production access point
python3 drone/tools/bench/seame.py network production setup

# Fixed name and channel
python3 drone/tools/bench/seame.py network production setup \
  --ssid seame-drone-lab --channel 11
```

`connect`, `disconnect`, and `status` have no additional options. The
production `connect` command retrieves the saved password and joins the saved
NetworkManager profile.

### Flight controller (FC)

Global FC options:

| Option | Meaning | Default |
|---|---|---|
| `--port PORT` | FC USB serial port. | Auto-detect STM32 `0483:5740` |
| `--write` | Allow commands that change FC configuration. | Off |

Commands:

```bash
# Read-only diagnostics and diff backup
python3 drone/tools/bench/seame.py fc dump

# Configure UART4 for MSP and save the FC configuration
python3 drone/tools/bench/seame.py fc --write enable-esp-uart

# Run one or more Betaflight CLI commands
python3 drone/tools/bench/seame.py fc run "get failsafe" "serial"

# Run write commands and save the result
python3 drone/tools/bench/seame.py fc --write run \
  "set vtx_power = 1" --save
```

`fc run` is read-only unless `--write` is supplied. `--save` requires
`--write`. Before write operations, the script saves a `diff all` backup.

**Option order:** `--write` and `--port` belong to the tool and go **before**
the command; `--save` belongs to `run` and goes **after** it. The same holds
for `fc_cli.py` run directly:

```bash
python3 drone/tools/bench/fc_cli.py --write run --save "set vtx_power = 1"   # right
python3 drone/tools/bench/fc_cli.py run --write --save "..."   # wrong: "unrecognized arguments: --write"
```

**Wait about 10 s between two FC commands.** Each one leaves the CLI, which
reboots the FC. A command or an MSP request sent while it reboots gets no
answer (2026-11-27: an `MSP_ACC_CALIBRATION` sent right after an `fc_cli.py`
run was lost, #189).

`fc dump`, `fc reboot` and `fc backup-firmware` do not change FC settings.

Every CLI session ends with `exit`, and Betaflight reboots when it leaves the
CLI. So `fc dump` and `fc run` reboot the FC; `fc reboot` does only that (used by
`test s2-06`). UART4 is already MSP at 115200, so `enable-esp-uart` is not in the
menu any more.

### MSP information and attitude

```bash
python3 drone/tools/bench/seame.py msp [shared-options] info
python3 drone/tools/bench/seame.py msp [shared-options] core
python3 drone/tools/bench/seame.py msp [shared-options] attitude
```

| Command | Extra option | Default |
|---|---|---|
| `info` | `--trace` | Off |
| `core` | `--trace` | Off; requires `--usb` |
| `attitude` | `--rate HZ` | `10` Hz |
| `info`, `core`, `attitude` | `--trace` | Off |

Examples:

```bash
python3 drone/tools/bench/seame.py msp info
python3 drone/tools/bench/seame.py msp --usb core --trace
python3 drone/tools/bench/seame.py msp attitude --rate 5
```

In the menu, **Read the FC** asks for the path first (ESP or FC USB). Direct
commands:

```bash
# Through the ESP bridge
python3 drone/tools/bench/seame.py msp attitude --rate 10

# Directly from the FC over USB
python3 drone/tools/bench/seame.py msp --usb attitude --rate 10

# Select a specific FC USB port
python3 drone/tools/bench/seame.py msp --usb --fc-port /dev/ttyACM0 attitude
```

Both modes use `--rate 10` updates per second by default and accept
`--trace`. The USB mode requires the FC to be connected directly by USB; it
does not require the ESP to be connected or configured. Stop `attitude` with
`Ctrl+C`.

### MSP Cycle 1a (ESP on USB)

Stage 1 only, before soldering: needs `--esp-on-usb` first.

```bash
python3 drone/tools/bench/seame.py msp cycle1a [options]
```

Cycle 1a uses a fake FC on the ESP USB port and tests the bridge without the
real FC.

| Option | Meaning | Default |
|---|---|---:|
| `-n N` | Number of MSP requests. | `500` |
| `--rate HZ` | Requests per second; `0` means maximum speed. | `50` |
| `--timeout SECONDS` | Wait time for each response. | `0.5` seconds |
| `--max-loss PERCENT` | Maximum estimated loss required for PASS. | `1.0%` |
| `--wait SECONDS` | Maximum time to wait for the bridge after ESP USB opens. | `20` seconds |
| `--csv FILE` | Save detailed request data and an analytics CSV. | Not saved |
| `--quiet` | Hide progress messages. | Off |
| `--trace` | Print raw MSP frames. | Off |
| `--esp-port-usb PORT` | ESP USB serial port. | Auto-detect |

Example:

```bash
python3 drone/tools/bench/seame.py msp cycle1a \
  -n 500 --rate 50 --max-loss 1 --wait 20 --csv cycle1a.csv
```

### Gateway session: `ground_link.py` (#102)

Bench ground for the gateway firmware (env `esp` / `esp_ota`, Protocol Spec v0 on 5759). It opens a session (HELLO / HELLO_ACK), streams SETPOINT at 50 Hz, shows STATE, and checks every ESP frame with the protocol's Receiver rules.

| Command | What it does |
|---|---|
| `python3 drone/tools/bench/ground_link.py --gen-psk` | Creates the 32-byte PSK in `~/.config/seame-drone/secrets.json` (mode 600). The gateway build reads the same file |
| `python3 drone/tools/bench/ground_link.py` | Session with the drone at 192.168.4.1 |
| `python3 drone/tools/bench/ground_link.py --host 127.0.0.1` | Any other address (for example a host test harness) |
| `--mask 8` | Override mask sent with ARM (ADR-010; 8 = yaw) |
| `--rate 50` | SETPOINT rate in Hz |
| `--print-every 0.5` | STATE print period in seconds |

Keys while it runs (type, then Enter):

| Key | Fault or action | Expected (ESP-S2-08) |
|---|---|---|
| `a` | ARM_CONTROL_REQUEST (operator only, REQ-SAF-023) | `ARM_CONTROL_ACK 0`, STREAMING. `4 FC_NOT_ANSWERING` if the FC is silent or has not acknowledged RC for 1 s (#188): after a failsafe or a new session, stream about 1 s first |
| `m R` / `n` | Mode 1 with roll R (−1000..1000) / neutral sticks | `last_ctrl_seq` grows; a bad value is refused with `bad command`, and the tool keeps running |
| `g` | Garbage: bad tag, replay, old seq, bad mode, random bytes | still STREAMING, `rx_rejected` +5 |
| `h` | Replay the recorded HELLO on a second connection | that connection closed after 2 s, session unchanged |
| `s` / `u` | Stop / restart UDP (link loss) | `LINK_FAILSAFE_ENTERED` about 250 ms after the last SETPOINT (printed) |
| `r` | RESUME_REQUEST (`n`, `u`, then wait 1.5 s) | `RESUME_ACK 0`, `LINK_RESUMED`. The 1.5 s covers 500 ms of neutral and, if the failsafe output had stopped, 1 s of RC acks after `u` (#188) |
| `c KEY` | CONFIG_GET (hex key, e.g. `c 40`) | `CONFIG_ACK` with the value |
| `t` | Drop only TCP (no BYE) | still STREAMING on UDP, `last_ctrl_seq` grows (ADR-005) |
| `R` | Reconnect: new TCP + HELLO, then ARM as the first frame under the new keys (operator action) | `ARM_CONTROL_ACK 0` on the new session, STREAMING throughout (one 20 ms neutral tick at the switch). The tool has one loop, so the SETPOINT stream pauses while it connects (up to 1 s each for the TCP connect and the HELLO): on a slow link `R` can cause `SETPOINT_STALE` or `LINK_FAILSAFE` by itself |
| `k` | Kill: close everything without BYE | the ESP fails safe; the next session gets `FAILSAFE_OUTPUT_ACTIVE` |
| `b` / `q` | BYE, then quit | – |

**Health line** (2026-11-10, #179, `FC_HEALTH`, spec v1.4), printed under each STATE line:
`fc=alive armed=0 flags=0x00000020 age status=40ms attitude=12ms analog=90ms reply=3ms req=… rep=… timeouts=0 errors=0 rc_sent=… rc_replaced=0`.
- `fc=LOST`: no FC reply for 250 ms. `armed=?`, `flags=?` and `status=?`: unknown (no status under 500 ms old), so never read as a value.
- `errors`: bad checksums, oversize frames, error replies and unexpected replies. Timeouts are counted only in `timeouts` (2026-11-13, #183 review).
- `no FC_HEALTH for N s`: no health message for over 1 s; the old line is not shown as current.
- `rc_replaced` growing: the FC UART can't keep up with RC at 50 Hz (#123).
- Replies show their code by name, for example `ARM_CONTROL_ACK 4 FC_NOT_ANSWERING` (ARM refused while the FC is silent or has not acknowledged RC continuously for 1 s, #188).

**When the Wi-Fi drops** (2026-11-09):
- **No old values:** the tool never reprints old values. After 1 s without STATE it prints `no STATE for N s`.
- **One error line:** a send error is printed once, not 50 times a second.
- **Session ended by the drone:** if nothing arrives for 3 s, the session is gone. This happens, for example, in SESSION_IDLE once the drone's TCP keep-alive has closed the connection. The tool then opens a **new session by itself** with neutral sticks. It never ARMs again by itself: type `a` (REQ-SAF-023).
- **TCP closed and not STREAMING:** the tool also opens a new session as soon as STATE shows LINK_FAILSAFE or SESSION_IDLE without TCP, because ARM and RESUME need TCP. The drone's keep-alive closes a dead TCP connection after a Wi-Fi drop, and when STATE comes back after a gap the tool checks TCP with a `CONFIG_GET 0x01`.
- **Unreachable:** a failed attempt is reported once, as `drone not reachable yet`, while the laptop is on another network.
- **Link loss while armed:** the drone stays in LINK_FAILSAFE (the ADR-004 output) until that new session's ARM.
- **TCP drops but STATE keeps coming:** nothing changes, and the session keeps running on UDP (ADR-005).

### Sensor check: `sensor_dash.py` (#236)

| Command | What it does |
|---|---|
| `python3 drone/tools/bench/sensor_dash.py` | FC over USB, read-only MSP, live page on http://127.0.0.1:8090 |
| `python3 drone/tools/bench/sensor_dash.py --port 8091 --fc-port /dev/ttyACM0` | Other page port, FC port given by hand |

Polls MSP_ATTITUDE at 25 Hz; MSP_SONAR_ALTITUDE, MSP_ALTITUDE, MSP_MOTOR and MSP_RC at 10 Hz; MSP_ANALOG and MSP_STATUS at 5 Hz. The page shows each value's age and measured rate; the bar at the top turns yellow after 250 ms without an answer and red after 1 s. CSV: `results/sensor_dash_<date>_<time>.csv`.

### PC take-off and hold: `pc_hold.py` (#236)

Ground program for the PC take-off: it uses `ground_link.py`'s session code, sends SETPOINT at 50 Hz with the HOLD flag (spec v1.7: the ESP puts AUX3 at 2000 µs, ALTHOLD + POS HOLD on), and reads `FC_TELEMETRY` (rangefinder, FC altitude, RC channels the FC uses, motors, debug, current, modes) at 10 Hz. With SD at ground control (LED off) the PC flies; with SD at the pilot (LED on) only the radio flies. SA always stays on the radio.

> [!warning] Props off on the bench first
> Drone lifted by hand, FC not on USB, two people, a finger on SA (Safety Rules #15, #18). No flight with props until the cage (#239) and the safety pilot's OK.

| Command | What it does |
|---|---|
| `python3 drone/tools/bench/pc_hold.py` | Session with the drone at 192.168.4.1, live page on http://127.0.0.1:8080 |
| `--mask 111` | Override mask sent with ARM (default 111: everything except SA and SD) |
| `--min-battery 14.0` | `t` is refused below this battery voltage (4S, 3.5 V per cell) |
| `--http-port 8080` | Port of the live page (it listens on 127.0.0.1 only) |
| `--rate 50` / `--print-every 1.0` | SETPOINT rate in Hz / status line period in s |

Keys while it runs (type, then Enter), or the same buttons at the top of the live page (all but `q`):

| Key | What it does |
|---|---|
| `a` | ARM_CONTROL_REQUEST (the operator only, REQ-SAF-023; the program never ARMs by itself) |
| `t [M]` | Take off to M metres (default 1.0, max 1.5): HOLD on, throttle 1825 µs (the FC's altitude target rises 22 cm/s) until the rangefinder reads target − 5 cm or the FC target is at the goal ((target − start) / 22 cm/s, 4.5 s for 1.0 m from the ground), then 1500 µs (hold): Betaflight takes the drone to its target. Refused unless the ESP is STREAMING, the FC is armed by SA, the override is active (SD at ground control), the rangefinder reads, the FC is not in failsafe, and the battery is above `--min-battery` |
| `h` | Hold here: throttle 1500 µs, HOLD on |
| `l` | Land: HOLD on, throttle 1225 µs (the FC target falls 23 cm/s) down to 0.15 m, then throttle low and HOLD off. Below 0.30 m, a height that has not fallen for 2 s with the vario about 0 also counts as the ground. A landing that takes longer than twice the estimated time holds (throttle centre) and asks the pilot to land with the radio: never throttle low in the air |
| `k` | Stop sending SETPOINT: the ESP's link failsafe starts after 250 ms. With HOLD on, the ESP holds (sticks and throttle 1500, AUX3 2000) until the pilot takes over (SD to pilot) or a new ARM is accepted (ADR-004 §2.7). Quit and start again to fly again |
| `q` | BYE, then quit |

Safe stops: no `FC_TELEMETRY` message for 0.5 s, or a failed check while climbing or landing, puts the throttle at centre with HOLD on; the program never climbs without a fresh height. A range of 0 or −1 is "no reading" (0 is what a Betaflight without the rangefinder answers). `max_age_ms` (the oldest value in the message, often the slow debug or current values) does not gate the climb. The climb also holds when, after lift-off (10 cm above the reading at `t`), the height has not risen 3 cm in 1.5 s, and when the rangefinder or the FC altitude passes target + 20 cm. Before lift-off there is no progress check: with props the motors spin up and the ALTHOLD I-term builds first.

At start and after a new session (the link dropped and came back) the program holds, throttle centre and HOLD on, until telemetry shows the drone on the ground (disarmed, or 1–15 cm). If it was flying, it stays in hold. The first SETPOINT after the operator's `a` is therefore the hold one, and the ESP keeps its hold output until then: a new ARM never cuts the throttle in the air. A lost session is reopened by itself; ARM stays the operator's `a`.

A failure inside the loop (a network error, a full disk for the CSV) is logged and the SETPOINT stream goes on.

The page (dark, large text, refreshed 10 times a second) shows the height and target with a bar, the FC altitude estimate and vario, the mode lights (ARMED, ANGLE, ALTHOLD, POSHOLD, OVERRIDE, FAILSAFE), SD and SA, "PC sends" next to "FC uses" (throttle and AUX3), the four motors with the front/back and left/right differences (Betaflight QUAD X order: 1 rear right, 2 front right, 3 rear left, 4 front left), roll and pitch, the debug values, battery V/A/mAh and the link (ESP state, override, FC alive, ages, packets/s). Every 0.1 s a CSV row goes to `results/pc_hold_<date>_<time>.csv`.

The rates come from the Betaflight 2026.6.2 source (`fc/rc.c` throttle curve, `flight/alt_hold_multirotor.c`) with this drone's settings (min_check 1050, thr_mid 50, thr_hover 30, thr_expo 80, ap_hover_throttle 1300, alt_hold_deadband 40, alt_hold_climb_rate 30). The rest band is rcCommand 1180–1580 around the hover throttle; stick 1825 → rcCommand 1611 → +22 cm/s, stick 1225 → rcCommand 1166 → −23 cm/s, stick 1500 → rcCommand 1297 (inside the band). While the stick is outside the band the FC moves its altitude target at that rate, also before the drone leaves the ground. `test_stick_values_match_betaflight_2026_6_2_rates` recomputes them.

### ESP AT commands (ESP on USB)

Every `esp` command needs `--esp-on-usb` first, e.g.
`seame.py --esp-on-usb esp query`. Only with a written procedure.

Global ESP option:

| Option | Meaning | Default |
|---|---|---|
| `--port PORT` | ESP USB serial port. | Auto-detect |

The `raw` command has one additional option:

| Option | Meaning | Default |
|---|---|---|
| `--wait SECONDS` | Maximum time to wait for each AT response. | `3` seconds |

Examples:

```bash
python3 drone/tools/bench/seame.py esp query
python3 drone/tools/bench/seame.py esp raw --wait 5 "AT+CWLAP"
python3 drone/tools/bench/seame.py esp raw "AT+GMR" "AT+CIFSR"
```

`restore` asks for confirmation by requiring the user to type `yes`.

### Fake FC responder (ESP on USB)

Stage 1 only: needs `--esp-on-usb` first. It starts a fake flight
controller that listens on the ESP USB serial port and responds to supported
read-only MSP requests with predefined mock data:

| MSP response | Mock value |
|---|---|
| API version | `1.46` |
| FC variant | `BTFL` |
| FC version | `4.5.1` |
| Board | `FAKE` |
| Status | Cycle time `125 µs`, sensors `0x23`, disarmed |
| Attitude | Roll `0°`, pitch `0°`, yaw `0°` |
| Analog | Battery value `0 V` |

```bash
python3 drone/tools/bench/seame.py --esp-on-usb msp fake-fc
```

Optional arguments:

| Option | Meaning | Default |
|---|---|---|
| `--esp-port-usb PORT` | ESP USB serial port where the fake FC listens. | Auto-detect |
| `--trace` | Print received requests and generated mock responses. | Off |

Example:

```bash
python3 drone/tools/bench/seame.py msp fake-fc --trace
```

This command keeps running until `Ctrl+C`. It only responds to the predefined
mock values above; it does not currently provide an interactive prompt for
changing attitude, battery, or status values. For an automated bridge test
that starts the fake FC and sends requests automatically, use `msp cycle1a`.

### Wi-Fi ESP to USB FC relay (ESP on USB)

Stage 2 rehearsal before soldering: needs `--esp-on-usb` first. The soldered
UART4 link replaces it.

If the ESP and FC are both connected to the same PC by USB, but are not
physically wired together, use the USB relay:

```text
PC ──Wi-Fi── ESP
             │ USB
             ▼
        PC USB relay
             ▲
             │ USB
             FC
```

The relay copies bytes in both directions:

```text
ESP USB serial → FC USB serial
FC USB serial  → ESP USB serial
```

This lets the ESP remain connected to the PC over Wi-Fi while the FC remains
connected directly to the PC by USB. The PC software acts as the missing
serial wire. It does not connect the ESP USB pins physically to the FC.

```bash
python3 drone/tools/bench/seame.py --esp-on-usb msp usb-relay
```

The defaults auto-detect both ports. To select them explicitly:

```bash
python3 drone/tools/bench/seame.py msp usb-relay \
  --esp-port-usb /dev/ttyUSB0 \
  --fc-port /dev/ttyACM0
```

Before starting:

1. Configure the ESP bridge and connect the PC to its Wi-Fi scenario.
2. Connect the ESP USB port to the PC.
3. Connect the FC USB port to the PC.
4. Do not run `fake-fc`, `cycle1a`, or another serial monitor at the same time.
5. Start the relay.
6. In another terminal, run a client command through the ESP bridge:

```bash
python3 drone/tools/bench/seame.py msp info
python3 drone/tools/bench/seame.py msp ping -n 1000 --rate 50
python3 drone/tools/bench/seame.py msp attitude
```

The relay is a byte forwarder, so it does not decode or modify MSP frames.
Stop it with `Ctrl+C`. This tests the Wi-Fi/ESP path plus the FC USB path, but
it also measures the extra PC serial relay rather than a direct physical
ESP-to-FC UART connection.

## ESP Bench Test Plan commands

Commands for the vault's *ESP Bench Test Plan*. Results go to `results/` (bare
file names, git-ignored: copy the numbers to #30 and the vault results log).
Props off, battery connected (the FC USB alone does not power the ESP, #164) and the ESP USB unplugged for every test.

### Stage 2 on the soldered link: `seame.py test`

The menu's **Bench tests** entry runs these, as does `seame.py test <id>`. Each
says what you have to do by hand and runs the steps in order.

| `test` | ID | What runs | What you do |
|---|---|---|---|
| `s2-01` | S2-01 | `msp info`, `msp ping -n 100 --csv s2-01.csv` | Check API 1.46 and 100/100 answers. |
| `latency` | S1-05 / S1-09 | `msp ping --stream --duration 600 --csv s1-05_soldered.csv` (asks duration and file) | Place the PC and the drone (next to each other, or coding room ↔ cage). Replaces `cycle1a` and `--loopback`, which need the ESP USB or a TX-RX jumper. |
| `s2-02` | S2-02 | `fc dump` → `msp --usb status-watch --csv s2-02.csv` → `fc dump` → `fc compare-diffs` | During the watch, press the ESP reset button 20×, about 5 s apart, then Ctrl+C. FAIL on FC timeouts, an FC reboot, arming, rising I2C errors or `reboot_required`. The dumps reboot the FC by themselves (CLI `exit`); that is outside the watch. |
| `s2-03` | S2-03 | `msp attitude` | Tilt the drone by hand. |
| `s2-04` | S2-04 (read) | `msp rc` | Move the sticks. |
| `s2-04-write` | S2-04 (write) | `msp rc-order --write` after you type `yes` | Only with MSP Override configured and approved. Sends roll 1200, pitch 1400, throttle 1000, yaw 1600, AUX1-4 at 1000; checks the readback against AETR1234; refuses when armed. |
| `s2-05` | S2-05 | `msp ping --stream --duration 300 --csv s2-05_ch6.csv` | Read the ELRS LQ on the radio. Only the current AP channel (6): changing it needs `network setup`, i.e. the ESP USB. |
| `s2-06` | S2-06 | `msp link-watch --duration 40 --csv s2-06.csv`, with `fc reboot` at 10 s and 25 s | Nothing; needs the FC on USB. A soldered wire cannot be unplugged, so the FC goes silent by rebooting while the ESP stays powered. PASS when each loss is reported within 500 ms. |
| `s1-08` | S1-08 | `msp ping --stream --duration 60 --csv s1-08_stream.csv` | **2026-11-06: this method no longer works** (the FC USB alone does not power the ESP, #164); method open. Was: USB power meter between the PC and the FC. Note the current with the ESP reset button held, then average and peak during the stream. ESP current = the difference. |

### Stage 1 (before soldering, ESP on USB)

Kept for reference and for a re-run with the ESP on its own USB (needs
`--esp-on-usb`).

| ID | Command | Notes |
|---|---|---|
| S1-01 | `esp backup` | Prints PASS when the image size equals the flash size. |
| S1-02 | `esp write-flash blink.bin`, then `esp write-flash` | The second command writes the newest backup back and checks that `AT` answers. Bring your own blink `.bin`. Both ask for `yes`. |
| S1-03 | `esp boot-log [--seconds 3]` | Resets the ESP twice: once read at 74880 (ROM text), once at 115200 (what the FC UART sees, run through an MSP parser). Saves both `.bin` files. |
| S1-04 | `network production reboot-test [--reboots 20]` | ESP on USB, production scenario set up. Resets the ESP through RTS, then times NetworkManager reconnect and the first ping. Writes `s1-04_softap_reboots.csv`. |
| S1-05 | `msp cycle1a --stream --sleep none --duration 600 --csv s1-05.csv` | 10 min at a true 50 Hz with Wi-Fi sleep off (ADR-006). Shows median, p99, max RTT and the longest silence between answers. |
| S1-06 | `msp cycle1a --stream --sleep modem --duration 600 --csv s1-06.csv` | Same, with modem sleep. Sleep only matters in station mode (the test scenario). |
| S1-07 | Not possible | AT transparent mode has a single link. Needs the custom firmware (ADR-007). |
| S1-08 | Manual | USB power meter. Record peak and average mA. **2026-11-06:** no longer works (#164); method open. |
| S1-09 | `msp ping --loopback --stream --duration 600 --csv s1-09_cage.csv` | Production scenario (the PC talks to the ESP directly). The ESP is far from the PC, so no fake FC: a jumper from the ESP TX pin to its RX pin echoes every request. See below. |
| S1-10 | Not possible | Needs the custom firmware. |

### S1-09 range test with a TX-RX jumper (before soldering)

1. ESP on USB, in the lab: `network production setup` (once).
2. Unplug the USB. Power the ESP from a power bank and wait about 10 s, until
   it has booted into the bridge. **Then** put a jumper between the TX and RX pins.
   With the jumper on at power-up, the AT firmware reads its own boot messages
   back as commands and may never reach the bridge.
3. Near the PC first, as a baseline: `network production connect`, then
   `msp ping --loopback --stream --duration 60 --csv s1-09_near.csv`.
4. ESP in the cage, PC in the coding room:
   `msp ping --loopback --stream --duration 600 --csv s1-09_cage.csv`.
5. `network production disconnect` to get the internet back.

Compare the two runs with each other, not with `cycle1a`: the loopback path has
no PC serial port in it, so its RTTs are a little lower.

### One at a time or `--stream`

By default `ping` and `cycle1a` send one request and wait for its answer before
the next. When the RTT is longer than the period (20 ms at 50 Hz), the real rate
drops: a 31 ms median RTT gives about 26 Hz, and 30,000 requests take about
19 minutes instead of 10.

`--stream` sends request *i* at exactly `start + i / rate`, without waiting.
Several requests are in flight at once. MSP v1 has no request IDs, so the
requests rotate through five read-only commands with short answers (API
version, FC variant, FC version, attitude, analog). After the run, each answer
is matched to a request with the same command, keeping the order (one ESP and
one UDP flow do not reorder packets) and choosing the smallest total RTT. A
request is lost when no answer fits it within `--timeout`.

The loss count is exact. Which request is marked lost can be ambiguous in one
rare case: a burst of at least five drops right after a backlog of more than
100 ms. Two pairings then fit equally, and the smaller RTTs are chosen.

Both modes add these lines to the analytics CSV:

| Metric | Meaning |
|---|---|
| `duration_s`, `effective_rate_hz` | How long the run really took and the real request rate. |
| `max_gap_ms`, `p99_gap_ms` | Longest (and p99) silence between two answers. This is what the ESP loss timeout `T_loss` must cover (OD-07). |
| `gaps_over_250ms` | Silences longer than `--gap-limit` (default 250 ms, the initial `T_loss` in ADR-004). |

`--sleep` is also available on `msp usb-relay` (it waits `--settle` seconds for
the ESP to boot first). `AT+SLEEP` is not saved: opening the ESP USB port resets
the ESP and restores the default, which is why it is set inside `cycle1a`.

## Command groups

With the ESP soldered to the FC:

| Command | Purpose | Hardware effect |
|---|---|---|
| `network connect` | Join the saved drone access point. | Changes PC network connection |
| `network disconnect` | Leave the drone access point. | Changes PC network connection |
| `network status` | Show the saved profile and connection state. | Read-only |
| `msp [--usb] info` | FC information through the ESP, or over the FC USB. | Read-only |
| `msp [--usb] attitude` | Continuously display roll, pitch, and yaw. | Read-only |
| `msp [--usb] rc` | Display the RC channels the FC sees. | Read-only |
| `msp [--usb] ping --stream --duration 60` | Latency and loss at a true 50 Hz. | Read-only |
| `msp [--usb] link-watch` | Report when the FC stops answering, and how fast. | Read-only |
| `msp --usb status-watch` | Log FC status changes (S2-02). | Read-only |
| `msp --usb core` | API version, status and attitude only (`info` covers it). | Read-only |
| `msp rc-order --write` | Send distinct AETR values and check the readback. | Sends RC values to the FC |
| `fc dump` | Save Betaflight read-only diagnostics and `diff all`. | Reboots the FC (CLI `exit`) |
| `fc run <command>...` | Run Betaflight CLI commands. | Read-only unless `--write`; reboots the FC |
| `fc reboot` | Reboot the FC. | Reboots the FC |
| `fc compare-diffs` | Compare the two newest `diff all` files. | No FC needed |
| `fc backup-firmware` | Read and verify the FC flash through DFU. | Read-only, requires `dfu-util` |
| `fc --write enable-esp-uart` | Configure FC UART4 for MSP at 115200 and save it. Already done. | Writes FC configuration |
| `test <id>` | Guided Stage 2 bench test (`test list`). | See the table above |

Need `--esp-on-usb` first (ESP on its own USB, never while it is wired to a
powered FC): `network setup`, `network reboot-test`, `network test setup`,
`msp cycle1a`, `msp fake-fc`, `msp usb-relay`, `msp ping --loopback`, and every
`esp` command (`query`, `backup`, `exit-bridge`, `raw`, `restore`,
`write-flash`, `boot-log`).

## Direct specialist scripts

The specialist scripts are intentionally still runnable directly for
troubleshooting and backwards compatibility:

- [`setup_test.py`](./setup_test.py) and [`setup_production.py`](./setup_production.py):
  network scenarios.
- [`fc_cli.py`](./fc_cli.py): Betaflight CLI and firmware backup.
- [`msp_check.py`](./msp_check.py): MSP checks and bridge cycles.
- [`esp_at.py`](./esp_at.py): low-level ESP AT operations.
- [`bridge_config.py`](./bridge_config.py): local profile and secret storage.
- [`msp.py`](../drone/ground/src/flight_interface/flight_interface/flight_interface/msp.py): shared MSP protocol and transport library, in the `flight_interface` ROS 2 package.

Generated measurements belong outside source directories. Hardware backups and
Wi-Fi secrets must never be committed.
