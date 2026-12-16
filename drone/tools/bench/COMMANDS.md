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

> [!warning] The FC must have the approved settings, and `--fc-diff` must be the dump taken after writing them
> The PC cannot read the FC's settings over the ESP. It computes the sticks from the `diff all` file you give and asks you to confirm it with `yes`. A file that does not match the FC gives other speeds: with the approved file on an FC that still has the committed settings (climb rate 30, hover 1300), the climb stick moves the FC target at 101 cm/s up and the land stick at 162 cm/s down (`althold_curve.target_rate_cms`). The speed guard below stops the PC moving the target further, but it does not bring back a target that is already ahead (up to 3 m with climb rate 30): only the right file prevents that.

| Command | What it does |
|---|---|
| `python3 drone/tools/bench/pc_hold.py --fc-diff drone/config/betaflight/2026.6.2/diff_all_<date>_<time>.txt` | Shows the settings and sticks from the file, asks for `yes`, then opens the session with the drone at 192.168.4.1 and the live page on http://127.0.0.1:8080 |
| `--fc-diff FILE` | Required. The FC's `diff all`, dumped after its last change. Refused at start if it does not begin with `# version`, has no `rateprofile N` line, does not set `ap_hover_throttle`, `alt_hold_climb_rate`, `alt_hold_deadband`, `thr_hover` and `thr_expo`, turns on `feature 3D` or sets `vbat_cutoff_percent` below 100 (both change the stick in `rc.c` L723-L733), does not set `altitude_source = RANGEFINDER_ONLY`, does not set an `msp_override_channels_mask` with throttle (4) and AUX3 (64) (the committed mask 8 is refused), does not set `debug_mode = AUTOPILOT_ALTITUDE` (without the FC target, `debug[2]`, nothing sees a wrong file before lift-off), does not set `serial_update_rate_hz` to at least 500 (the ESP's polls fit only then, `fc_link.hpp` L40-L50), is above the approved envelope (`alt_hold_climb_rate` > 5, `ap_throttle_max` > 1500), or would make stick 1500 µs move the height or never engage ALTHOLD |
| `--mask 111` | Override mask sent with ARM (default 111: everything except SA and SD) |
| `--min-battery 14.0` | `t` is refused below this battery voltage (4S, 3.5 V per cell) |
| `--hold-s 60` | Seconds to hold at the target after a take-off before landing by itself |
| `--http-port 8080` | Port of the live page (it listens on 127.0.0.1 only) |
| `--rate 50` / `--print-every 1.0` | SETPOINT rate in Hz / status line period in s |

Keys while it runs (type, then Enter), or the same buttons at the top of the live page (all but `q`):

| Key | What it does |
|---|---|
| `a` | ARM_CONTROL_REQUEST (the operator only, REQ-SAF-023; the program never ARMs by itself) |
| `t [M]` | Take off to M metres (default 1.0, max 1.5), only from the ground (phase idle). 1) Engage: HOLD on, throttle 1500 µs (inside the band, and above the 1288 µs "throttle raised" that ALTHOLD needs) until `FC_TELEMETRY` shows ALTHOLD and a `debug[]` written by this ALTHOLD in debug_mode AUTOPILOT_ALTITUDE (`debug[0]` within `ap_throttle_min`..`max`, `debug[1]` 100–200, `debug[2]` and `debug[3]` within 15 cm of the FC altitude: ALTHOLD puts its target at the current altitude, `alt_hold_multirotor.c` L65-L69). Betaflight writes `debug[]` only in the debug_mode set on the FC and only while ALTHOLD runs, and never clears it, so this catches an FC without AUTOPILOT_ALTITUDE and the last flight's values. Not within 1 s: cancelled into LANDED (see below), with the condition that failed (AUX3 not at the FC, throttle never raised, no altitude, or the `debug[]` value that is wrong). 2) Climb: the stick for 20 cm/s (1881 µs with the approved settings) until the rangefinder reads target − 5 cm, or, after lift-off, the FC target (`debug[2]`) reaches the goal. No lift-off (10 cm above the start) within 6 s: it gives up and lands. After lift-off the climb ends at the latest after twice the time the FC target needs from there, and says "climb not finished". 3) Hold `--hold-s`, then land by itself. Refused unless the ESP is STREAMING, the FC is armed by SA, the override is active (SD at ground control), the rangefinder reads 1–5 cm, the FC altitude is within 5 cm of 0 (it tracks the MTF-02P), the FC no longer reports ALTHOLD (the bit is read 5 times a second and can lag a landing), the FC is not in failsafe, the battery is above `--min-battery`, and the pre-flight latch is set (the PC saw the FC disarmed for sure before this arm, and nothing since could have been a flight; see LANDED below) |
| `h` | Hold: throttle 1500 µs, HOLD on, no automatic landing (also not after SD comes back from the pilot). Refused in idle: idle is on the ground, and HOLD there would engage ALTHOLD on the floor; idle holds by itself in the air. Stick 1500 stops moving the FC's altitude target; it does not move the target to the drone. Betaflight keeps the target within 1 s × `alt_hold_climb_rate` of the drone (`alt_hold_multirotor.c` L145: 50 cm with the approved 5), so after `h` the drone can still go up to 50 cm on to the target |
| `l` | Land: HOLD on, the stick for −20 cm/s (1130 µs with the approved settings) until the rangefinder reads 2 cm or less for 1 s, then LANDED (the land stick with HOLD on, see below); the pilot disarms with SA. At 4 cm or less, a height that has not fallen for 2 s with the vario about 0 also counts as the ground. Either end needs two things. First (unless it is already "ground"), with `debug_mode = AUTOPILOT_ALTITUDE`, the FC's altitude target (`debug[2]`) at 5 cm or less, from an ALTHOLD that held its target above 20 cm, kept for the floor run (see Ground below): with RANGEFINDER_ONLY a false low reading in the air fools the FC altitude too, but the FC moves its target only while it is within 50 cm of that altitude (`alt_hold_multirotor.c` L145-L147), so at 1 m the target stays about 100. This covers a false reading only when the target was 50 cm or more above it: a false 2 cm at 40 cm lets the land stick bring the target down within (40 − 5) / 19.93 = 1.8 s, and the landing can then end in the air (how often the MTF-02P reads falsely low is not measured); it then ends in LANDED, which goes on with the land stick under ALTHOLD (a descent the FC drives), not a throttle cut. Second, evidence that the drone came down: "ground", or a floor run that came from 20 cm or less, or the land stick sent for the time the FC target needs to come down from the start height at the land rate (the start height is the reading at `l`, or, in a floor run that is not confirmed, the reading before that run; only the time the land stick was sent counts, not a target frozen in a gap, and at most 0.25 s per loop step, the ESP's link failsafe, so a stalled loop is no descent). Example: `l` at 100 cm, then 98, 96 and a false 2 cm: the landing goes on for at least (100 − 2) / 19.93 = 4.9 s of land stick, and then ends only if the FC target is down too. In a gap the PC keeps the land stick only if the last two readings were 20 cm or less; otherwise it freezes the target (throttle centre) until it reads again. A landing that takes longer than twice the estimated time holds (throttle centre) and asks the pilot to land with the radio; when it reads the floor but cannot end (the FC target stays up), the line says the same as `l` there: "the PC cannot confirm the floor: if you SEE it on the floor, disarm with SA; otherwise SD to pilot and land". The line gives the FC target and altitude: never throttle low in the air. Refused when it is "air" but reads the floor ("it reads N cm but the PC cannot confirm the floor: if you SEE it on the floor, disarm with SA; otherwise SD to pilot and land": a false reading at height looks the same, and the land stick would take the FC, which believes the reading, down from there). Refused in LANDED. Refused while ALTHOLD is off unless it is "ground" (the land stick would be a low raw throttle; reading the floor, the answer is "ALTHOLD not on yet (the hold turns it on)"); ALTHOLD lost during a landing stops it the same way unless it is "ground". Also refused after a settings mismatch or a wrong FC altitude, and while the pilot flies (SD at the pilot) |
| `k` | Stop sending SETPOINT: the ESP's link failsafe starts after 250 ms. With HOLD on, the ESP holds (sticks and throttle 1500, AUX3 2000) until the pilot takes over (SD to pilot) or a new ARM is accepted (ADR-004 §2.7). Quit and start again to fly again. While the FC is armed (or not known) the first `k` only warns ("the ESP will send 1500 us + HOLD (its hold failsafe) until SA"); `k` again within 3 s does it |
| `q` | BYE (after the hover summary, if there is one), then quit. While armed (or not known) it needs a second `q` within 3 s, like `k` |

Safe stops: no `FC_TELEMETRY` message for 0.5 s, or a failed check while climbing or landing, puts the throttle at centre with HOLD on. A range of 0 or −1 is "no reading" (0 is what a Betaflight without the rangefinder answers). The MTF-02P drops readings now and then (685 empty rows on 2026-12-14, all at 5–20 cm held by hand): a gap shorter than 0.3 s is ridden through with the FC target frozen; a longer one stops the climb. While landing, a gap after a last reading of 20 cm or less does not stop the descent (hovering blind next to the floor is worse than touching down), and a gap higher up freezes the target until the readings come back or the landing time runs out. `max_age_ms` (the oldest value in the message, often the 5 Hz status or current values) does not gate the climb; throttle low and the pre-flight latch do use it (at most 300 ms). The climb also stops (hold, no automatic landing) when, after lift-off, the height has not risen 3 cm in 1.5 s. Above target + 20 cm the PC brings the FC target down with the land stick until the rangefinder reads the target, then holds and still lands by itself (the automatic landing waits for the correction). It has a landing's limits: it stops, holds and does not start again in that hold when the drone is not 2 cm lower every 2 s, after twice the time the land rate needs (at least 4 s), or when telemetry goes stale. It starts on the rangefinder, or on the FC altitude when the rangefinder also reads above the target, so a disagreement between the two cannot flip it every frame. Without fresh telemetry it stops at once (throttle centre): the target never moves blind.

Alarms (red banner on the page, one line in the log when they start). All are raised only while the PC flies: fresh telemetry, armed, override on. With SD at the pilot the radio flies: the page shows an orange notice instead ("SD AT THE PILOT ...", or the mismatch notice).
- **ALTHOLD off in the air** (climbing, holding or landing): "NO ALTHOLD IN THE AIR - PC CANNOT HOLD, DRONE WILL SINK: SD to pilot (LED on) NOW, then land". Without ALTHOLD stick 1500 is rcCommand 1297: 0.297 × `throttle_limit_percent` 60 % = 0.178, then `thrust_linear` 30 (`pid.c` L523-L528, × 0.753) = 0.134 of full throttle (`mixer.c` L756). ALTHOLD's hover is (1230 − 1050) / 950 = 0.189 (`mixer.c` L803). So the drone sinks. The PC keeps sending 1500. It clears when ALTHOLD comes back.
- **Settings mismatch** ("TOO FAST - THE FC DOES NOT HAVE THE --fc-diff SETTINGS: SD to pilot (LED on) NOW, then land; restart with the right diff"): with ALTHOLD on, the drone faster than 60 cm/s up or down (rangefinder over 0.5 s, each telemetry message once), or, while climbing, landing or correcting an overshoot, the FC target (`debug[2]`) moving faster than 40 cm/s, in 2 measurements in a row. A measurement is a telemetry message that added a new sample; a gap or a repeated value neither counts nor resets the count. One wrong reading is not a speed: a reading equal to the one before adds no sample within 0.2 s (the ESP copies the last reading into every message, `fc_link.cpp` L534-L540; it polls the rangefinder and `debug[]` every 100 ms, `kRangePeriodMs` and `kDebugPeriodMs` in `drone/lib/protocol/include/sd/fc_link.hpp` L34 and L38, so the same value after 0.2 s is a height that stands still and is added), and each end of the 0.5 s window is the median of 3 samples (5 samples needed). The approved settings never ask for more than 20 cm/s from the PC (50 cm/s at full stick), so either means the FC does not have the `--fc-diff` settings. The PC holds (throttle centre) and cancels the automatic landing. The mismatch stays until the program is restarted: an ALTHOLD drop or a new session does not clear it, and `t` and `l` stay refused. Back in idle (on the ground) the red alarm becomes an orange notice to restart. The guard stops the PC moving the target further; it does not bring back a target that is already ahead.
- **Wrong FC altitude** ("FC ALTITUDE WRONG - TARGET FAR FROM THE FC ALTITUDE (false rangefinder reading or a fall): SD to pilot (LED on) NOW, then land; do not disarm in the air"): with `debug_mode = AUTOPILOT_ALTITUDE` and ALTHOLD on, the FC target (`debug[2]`) and the FC altitude (`debug[3]`, the same `getAltitudeCmControl()` the target window uses, `autopilot_multirotor.c` L297 and L340-L341) more than 50 + 10 = 60 cm apart for 0.3 s over 2 messages or more. While ALTHOLD runs they are never more than 1 s × climb rate (50 cm) apart (`alt_hold_multirotor.c` L145-L147), so a bigger gap means the FC altitude jumped (with RANGEFINDER_ONLY a false reading is the FC altitude) or the drone fell; the FC then drives the throttle on a wrong error, up to `ap_throttle_max`. Example: holding at 1 m, the rangefinder sticks at 2 cm: target 100, altitude 2, 98 cm apart: the alarm. The PC holds, `t` and `l` are refused, no floor notice shows under it, and it stays until the program is restarted (in idle an orange notice). Checked in hold, climb, landing and at the start; any step without the check (idle, engage, the pilot flying, ALTHOLD off) starts the 0.3 s again. On a floor reading only a target above the altitude counts (the land stick may have taken the target 50 cm below it, also in a hold after a landing); off the floor both ways count (a false high reading drives the FC down). Before lift-off a target more than 60 cm ahead can only come from a climb rate other than the `--fc-diff`'s, so that one is the settings mismatch. On a floor reading the line adds "if you SEE it on the floor: disarm with SA": the PC cannot tell a real floor from a false reading at 1 m (both read 2 cm), the pilot can. The PC keeps HOLD on under this alarm (with ALTHOLD the FC may drive up to `ap_throttle_max`; HOLD off would be stick 1500 without ALTHOLD, which sinks): a team choice still to confirm.

**LANDED, and no throttle low while armed** (decision of 2026-12-16, ADR-010): while the FC is armed, or its armed state is not known for sure, the PC never sends throttle low (1000 µs, HOLD off) by itself. Eleven review rounds kept finding false-reading sequences that made the PC decide "on the ground" at 0.3–1 m: with RANGEFINDER_ONLY the reading, the FC altitude and the target ALTHOLD takes when it engages all come from the MTF-02P, so nothing can confirm the floor. Every place that used to cut the throttle now goes to the phase LANDED:
- LANDED sends the land stick (1130 µs) with HOLD on. With ALTHOLD on, the FC target sinks at 20 cm/s, at most 50 cm below the FC altitude, but only while it is less than 50 cm from the FC altitude: a target already 50 cm or more above it (a rangefinder stuck low under the climb stick before lift-off) cannot move, and ALTHOLD keeps climbing towards it blind (review round 13 R5, open: SD to the pilot) (`alt_hold_multirotor.c` L145-L146), and the ALTHOLD throttle falls (P = error × 0.15, I = error × 0.06 per s, clamped to `ap_throttle_min` 1100, `autopilot_multirotor.c` L297-L333): about 1222 µs at touchdown, 1203 after 5 s, 1158 after 20 s, 1100 after about 40 s (council simulation with hover 1230, not yet measured). A false "on the ground" in the air is then not a cut: the throttle goes below hover and keeps falling; with a reading stuck at a false low value the FC cannot see the descent, so its speed is not controlled (SD to the pilot). With ALTHOLD off after a possible flight (`may_fly`: ALTHOLD seen on, "air", a reading above 5 cm, or the pilot's throttle at or above 1288 µs since the last sure disarm; one false reading above 5 cm is enough) it sends 1500 µs instead: raw 1297, 0.134 of full throttle, below the 0.189 hover, a sink rather than the land stick's raw 1083 (about motor idle). With ALTHOLD never on, the land stick: it is below the 1288 µs raised threshold, so ALTHOLD engages under it only if the throttle was raised since the arm (`core.c` L847-L849, L1178), which includes the PC's own 1500 µs in a failed engage.
- LANDED stays until the FC is disarmed for sure: high readings, SD to the pilot and back, a new session do not end it. `t`, `h` and `l` are refused. The page shows the red "LANDED (PC): if you SEE it on the floor, disarm with SA now; if it is in the air, SD to pilot", and the log repeats it every 5 s. The procedure: the pilot disarms with SA as soon as the drone is on the floor; to fly again, disarm, then arm again.
- **Disarmed for sure**: a fresh `FC_TELEMETRY` without the ARMED bit and a fresh `FC_HEALTH` (under 1 s) with armed 0 from an `MSP_STATUS` under 500 ms. The ARMED bit alone is not enough: it reads 0 whenever the ESP has no fresh `MSP_STATUS` (`fc_link.cpp` L511-L514). Then the PC sends throttle low (idle), from every phase.
- **The pre-flight latch**: set by a sure disarm. While it is set, idle sends throttle low with the drone armed on the floor (Safety Rule #7: arm with SD at the pilot, SD to the PC, `a`, `t`). It is cleared, until the next sure disarm, by `t`, any command other than throttle low, stale `FC_TELEMETRY` or `FC_HEALTH`, an `FC_TELEMETRY` whose oldest value is older than 300 ms or unknown (`max_age_ms`: the ESP repeats old rc[] and range values, so they would prove nothing; the bench logs of 2026-12-10 never passed 208 ms), the ALTHOLD or FAILSAFE bit, a reading above 5 cm, "air", the pilot's throttle at or above `min_check` (1050 µs) with SD at the pilot, or no reading for 0.3 s while the pilot flies. Program start and a new session clear it too. Without it `t` is refused ("arm history unknown or the drone may have flown since the arm; disarm with SA and arm again"). This fails safe but can cost an arm: one message with `max_age_ms` above 300 ms, `FC_HEALTH` missing for 1 s, or `FC_TELEMETRY` missing for 0.5 s before `t` ends the latch, and idle goes to LANDED (disarm and arm again). `max_age_ms` with `FC_HEALTH` running is still to be measured on the bench.
- Defence in depth: at the one point where the command is sent, a throttle low that none of these rules allows is replaced by LANDED and logged as "BUG: throttle low blocked".
- Still to measure on the props-off bench before any flight: that `debug[0]` only falls in LANDED, the motors and POS HOLD on the floor, a 3 s MTF dropout in LANDED (ALTHOLD re-engages at the floor, about 1230 µs for up to 0.2 s), and that a lost `MSP_STATUS` never gives throttle low. The ARMED bit off without a sure disarm counts as "not known", never as the floor. Unverified: whether ground effect lifts the drone at about 1220 µs in the first seconds.

**Ground or air** is one decision, used by idle, hold, the SD hand-back, the engage, the end of a landing, the ALTHOLD-lost alarm and a new session. It changes only on evidence, and each telemetry message counts once:

- **Air**: armed and 3 readings in a row above 10 cm over at least 0.3 s (a 6–10 cm reading on the floor never makes it "air"); a gap neither ends nor completes it. A reading equal to the one before within 0.2 s is the same ESP poll copied into a new message and counts once. The PC's own climb makes it "air" at lift-off.
- **Ground**: disarmed for sure; or armed with every reading at 1–5 cm for 1 s (a "floor run"), where the reading before that run was 20 cm or less (the drone came down; a jump from 1 m to 3 cm is a false reading, not the ground). With no decision yet (start, new session) the reading before, if there is one, must also be 20 cm or less, and the FC altitude within 5 cm of 0. A gap neither starts nor ends a floor run; the run can end its time in a gap. With `debug_mode = AUTOPILOT_ALTITUDE` a floor run also needs a second sign that is not the rangefinder: the FC target (`debug[2]`) at 15 cm or less, from an ALTHOLD that, without a break, held its target above 20 cm at some point: the stick brought that target down (a landing), and a centred stick never moves it by itself. A target above 20 cm counts only from 0.2 s after the ALTHOLD bit was first seen (`debug[]` is polled every 100 ms and can still carry the old target). A break is a message without the ALTHOLD bit, stale telemetry, a new session, or a target that moves further than the FC can move it (climb rate × the time between messages + 10 cm; 50 cm/s × 0.1 s + 10 = 15 cm), because the bit is polled only at 5 Hz and a short break can be missed. The last such target seen in a floor run is kept for that run, so a telemetry gap or one message without the ALTHOLD bit at touchdown does not stop a normal landing from ending; a reading above 5 cm ends the run and what it kept. With ALTHOLD off `debug[]` keeps the values of the last ALTHOLD (`debug.h` L29: written only by `altitudeControl`, which runs only in ALTHOLD), and ALTHOLD that comes on during the run takes the current FC altitude as its target (`altHoldReset`, `alt_hold_multirotor.c` L65-L69), which with RANGEFINDER_ONLY is the reading itself, true or false (no outlier gate, `position_estimator.c` L476-L484). So neither is a second sign: a false 15 then 2 cm at 1 m looks exactly like a pilot landing without ALTHOLD, and the PC's own hold re-engaging ALTHOLD at a false 12 or 2 cm would give a target of 12 or 2 (review round 10: timing the trust from the floor run let a false 12 cm before it confirm a floor at 1 m). Since 2026-12-16 this decision no longer cuts the throttle: it only chooses between hold and LANDED. Only a disarm with SA ends the hold (the near-floor notice says so) after: a pilot landing without ALTHOLD (the pilot disarms with SA right after every landing anyway); a new session during the floor part of a landing; a fall back to the floor after a weak lift-off (the climb stops and holds); ALTHOLD that dropped at touchdown before the FC target was seen low in that floor run.
- Without evidence the last decision stays. Stale telemetry does not change ground or air (it breaks the ALTHOLD tracking above, which a floor run keeps once it saw a trusted target). Every new session forgets the old runs, and one with no fresh "on the ground" message makes the decision unknown again (the pilot may have flown meanwhile).
- The page shows it next to the phase, the CSV has `where` and `floor_ok` columns, and each change goes to the log (`ground/air: ground -> air`). The landing lines say which evidence ended it (`landed (2 cm for 1 s; ground)`).

Hold goes to idle (throttle low, HOLD off) when the FC is disarmed for sure, and to LANDED when it is "ground" with a floor run of 1 s now, whoever flies. One floor reading is not enough, so readings that swap between 4 and 7 cm never flip idle and hold.

Idle sends throttle low while the drone is on the ground and the pre-flight latch is set; armed without it, idle goes to LANDED on a floor reading and holds otherwise. "Air": the PC holds. While the pilot flies (SD at the pilot) it also holds at once on any reading above 5 cm or no reading for 0.3 s: the FC ignores the PC's sticks, so holding costs nothing, and SD flipped in the air then gets a hold. With the override on, a reading above 5 cm ends the pre-flight latch and holds. Telemetry stale in idle, or the ARMED bit off without a sure disarm: hold when it is "air", otherwise LANDED at once (never 1500 µs + HOLD on the floor, which would raise the throttle and engage ALTHOLD there); a 0.5 s gap before `t` therefore ends in LANDED, and the pilot disarms and arms again. With SD at the pilot and no latch, a pilot take-off from the floor also goes to LANDED: the FC ignores the PC's sticks, and SD handed back in the air then gets the LANDED descent, not a hold; `h` is refused.

Holding near the floor (every reading 10 cm or less) for 3 s without a confirmed floor (a pilot landing through a gap that began above 20 cm, or a steady 6–10 cm floor) shows the orange notice "HOLDING NEAR THE FLOOR, FLOOR NOT CONFIRMED: if it is on the floor, disarm with SA". The PC cannot tell such a floor from a hover, so it holds and does not cut the throttle by itself.

SD flipped while armed (the OVERRIDE bit in fresh telemetry):
- **To the pilot** during a PC climb, landing or hold: the PC drops its overshoot correction and its automatic landing and only holds (the FC ignores its sticks). No red alarm while the pilot flies. `l` is refused.
- **Back to the PC in the air**: hold. If ALTHOLD was off while the pilot flew, ALTHOLD takes the current height (`alt_hold_multirotor.c` L65-L69); if the pilot flew with ALTHOLD on (SC), the FC keeps the pilot's target, which can be up to `alt_hold_climb_rate` × 10 cm (50 cm with the approved 5) from the drone. If the pilot interrupted a PC flight (climb, landing, or the hold after a take-off), the PC lands by itself `--hold-s` later (`l`: now, `h`: stay; `h` while the pilot flies cancels it too); otherwise it waits for `l`. After a settings mismatch there is no landing by the PC (`l` is refused): the pilot lands. The speed meters start over, so the pilot's own climb is not read as a mismatch. The ALTHOLD-lost alarm waits 1 s after the hand-back (the FC needs the HOLD first, and the bit comes 5 times a second).
- **Back to the PC on the ground** ("ground" with a floor run of 1 s now): LANDED at once (in idle with the pre-flight latch still set: idle, neutral). "Ground" without that (a gap, 6–10 cm, or one floor reading): the PC holds with no alarm and goes to LANDED after a floor run of 1 s. In idle, SD back with no floor reading now also holds. Never throttle low without a floor reading.
- **Back to the PC, "air" but reading the floor** (it came down through a gap from above 20 cm): the PC holds and says "it reads N cm but came down from M cm, floor not confirmed: holding; if you SEE it on the floor, disarm with SA, otherwise SD to pilot and land". `l` is refused. If the run came down (from 20 cm or less) but is not yet "ground" (under 1 s, the FC target still up, or no FC target held since before it), it says which; it goes to LANDED after 1 s only with a held target, otherwise it holds until a disarm.

How the thresholds read in real height (bench table 2026-12-14, `seame_min1`, CHANGELOG): real 0/2/5/8/10/15/20 cm gives MTF 1/1/2/2/4–5/10/14 cm. So "on the ground" (5 cm) is about 10 cm real, "landed" (2 cm) up to 8 cm real, and the ground check (4 cm) about 10 cm real. Betaflight reports the vario with a 10 cm/s deadband (`position.c` L138-L139: reported = true − 10 above 10, else 0), so a reported 5 cm/s is a true 15 cm/s.

Hover summary: at the end of the automatic hold, at `l` or `h` after it, and at `q`, the program logs the mean motor output over the hold, one sample per telemetry message, only with ALTHOLD and the override on, off the ground, and from 3 s after the climb (and 3 s after the end of an overshoot correction). With `debug_mode = AUTOPILOT_ALTITUDE` (read from `--fc-diff`) it also logs the mean `debug[0]`, the ALTHOLD throttle (`autopilot_multirotor.c` L320-L338: 1000 + (P + I + D + F + hover − 1000) × the tilt factor, clamped to `ap_throttle_min`..`max`), and the share of samples at that clamp. Taken level and away from the clamp, it is close to the hover throttle for `ap_hover_throttle`. With another debug mode it says "no hover throttle".

At start and after a new session (the link dropped and came back) the program holds, throttle centre and HOLD on, until telemetry shows the drone on the ground (disarmed at once; armed, a floor run of 1 s with the FC altitude near 0 and, with AUTOPILOT_ALTITUDE, an FC target brought down from above 20 cm, which an armed start does not have: armed on the floor at the start, LANDED until SA). If it was flying, it stays in hold. If it reads the floor (1–5 cm) for 1 s with no reading above 20 cm just before, the FC altitude within 5 cm of 0, no current FC target above 15 cm and no red alarm, but cannot confirm it (no FC target brought down), it goes to LANDED too ("on the floor for 1 s at the start (not confirmed)"); the same for a hold that began there before any "air" (a gap at the start: "never seen in the air (not confirmed)"). 1500 µs with HOLD on the floor would engage ALTHOLD there at hover throttle (review round 12). A floor run right after a higher reading (100 cm, then a false 3 cm), with the FC altitude or its target up, or under the wrong-FC-altitude alarm stays a hold (the near-floor notice after 3 s: if it is on the floor, disarm with SA). The wrong-FC-altitude alarm is checked at the start too, and no notice shows under a red alarm. The first SETPOINT after the operator's `a` is therefore the hold one, and the ESP keeps its hold output until then: a new ARM never cuts the throttle in the air. A lost session is reopened by itself; ARM stays the operator's `a`.

A failure inside the loop (a network error, a full disk for the CSV) is logged and the SETPOINT stream goes on.

The page (dark, large text, refreshed 10 times a second) shows the alarm banner, the height and target with a bar, the FC altitude estimate and vario, the time left before the automatic landing, the settings and sticks in use, the mode lights (ARMED, ANGLE, ALTHOLD, POSHOLD, OVERRIDE, FAILSAFE), SD and SA, "PC sends" next to "FC uses" (throttle and AUX3), the four motors with the front/back and left/right differences (Betaflight QUAD X order: 1 rear right, 2 front right, 3 rear left, 4 front left), roll and pitch, the debug values, battery V/A/mAh and the link (ESP state, override, FC alive, ages, packets/s). Every 0.1 s a CSV row goes to `results/pc_hold_<date>_<time>.csv`. The last columns are `wall_time` (local clock), `pc_speed_cms` (the speed guard's value), `fc_target_cms` (the FC target's rate), `alarm` (`MISMATCH`, `ALT_GAP` or `NO_ALTHOLD`), `lifted`, `correcting` (an overshoot correction), `where` (`ground`, `air` or empty: not known), `floor_ok` (the current floor run came down), `preflight_ok` (the pre-flight latch), `may_fly` (it may have flown since the last sure disarm) and `event` (the program's messages since the previous row). The file is flushed once a second. Every message also goes, with its time, to `results/pc_hold_<date>_<time>.log`, which starts with the `--fc-diff` path and its SHA-256, the settings, the sticks and the arguments.

The sticks come from `althold_curve.py`, which repeats the Betaflight 2026.6.2 arithmetic (`fc/rc.c` throttle curve, `flight/alt_hold_multirotor.c` band and rate, `fc/core.c` throttle raised) on the settings in `--fc-diff`, and picks the stick closest to 20 cm/s without going faster. With the settings approved for the first tests (2026-12-15: min_check 1050, thr_mid 50, thr_hover 30, thr_expo 80, ap_hover_throttle 1230, alt_hold_deadband 40, alt_hold_climb_rate 5, ap_throttle_max 1500) the rest band is rcCommand 1138–1538; stick 1881 → rcCommand 1722 → +19.9 cm/s, stick 1130 → rcCommand 1083 → −19.9 cm/s, stick 1500 → rcCommand 1297 (inside the band). While the stick is outside the band the FC moves its altitude target at that rate, also before the drone leaves the ground. `drone/tests/tools/test_althold_curve.py` checks the arithmetic against the earlier worked examples (1825 → +22.1 cm/s, 1225 → −23.3 cm/s with hover 1300 and climb rate 30) and against two curves computed by a float32 C build of `rc.c`. Python computes in double and Betaflight in float: a table value right on .5 can round the other way (1 value off by 1 µs in 4851 other curves; none for these settings).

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
