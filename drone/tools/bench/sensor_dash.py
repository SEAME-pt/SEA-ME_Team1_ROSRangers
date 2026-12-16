#!/usr/bin/env python3
"""Sensor check over the FC USB, with the flight dashboard (#236). Props off.

Reads the FC over its USB port with read-only MSP requests and shows the values
live on the dashboard page (dashboard.html): attitude, rangefinder, altitude
estimate, motors, the channels the FC uses, battery and arming state. Nothing
goes through the ESP or the Wi-Fi, and nothing is written to the FC.

Use it before any flight to check, with the drone in the hand:
  - tilt right / left / nose up / nose down / turn: the drawing follows;
  - lift the drone off the bench: the MTF-02P height follows;
  - move SA, SB, SC, SD: the switch panel follows;
  - battery voltage matches a meter.

  python3 drone/tools/bench/sensor_dash.py            # then open http://127.0.0.1:8090
  python3 drone/tools/bench/sensor_dash.py --port 8091 --fc-port /dev/ttyACM0

Every value is also written to results/sensor_dash_<date>.csv.
"""

import argparse
import csv
import json
import pathlib
import struct
import sys
import termios
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[2]
# msp.py lives in the flight_interface ROS 2 package (#96); only its framing
# helpers (encode_request, Parser, decode) are used here.
sys.path.insert(0, str(REPO / "drone/ground/src/flight_interface/flight_interface"))
from flight_interface import msp  # noqa: E402

PAGE_FILE = HERE / "dashboard.html"
RESULTS_DIR = REPO / "results"

# Read-only MSP commands not named in msp.py. Payload layouts as in the C++
# protocol library (drone/lib/protocol/src/msp.cpp, decode_rangefinder,
# decode_altitude, decode_motors), checked against Betaflight 2026.6.2 in #236.
MSP_SONAR_ALTITUDE = 58
MSP_MOTOR = 104
MSP_ALTITUDE = 109

# (command, period in seconds). Attitude at 25 Hz like STATE; the rest at
# 10 Hz like FC_TELEMETRY; battery and status at 5 Hz.
POLLS = (
    (msp.MSP_ATTITUDE, 0.04),
    (MSP_SONAR_ALTITUDE, 0.1),
    (MSP_ALTITUDE, 0.1),
    (MSP_MOTOR, 0.1),
    (msp.MSP_RC, 0.1),
    (msp.MSP_ANALOG, 0.2),
    (msp.MSP_STATUS, 0.2),
)
READ_ONLY = {cmd for cmd, _ in POLLS}
REPLY_TIMEOUT_S = 0.1
MOTORS = 4
RC_CHANNELS = 8

CSV_FIELDS = (
    "t_s",
    "roll_deg",
    "pitch_deg",
    "heading_deg",
    "range_cm",
    "alt_cm",
    "vario_cms",
    "m1",
    "m2",
    "m3",
    "m4",
    "rc_roll",
    "rc_pitch",
    "rc_yaw",
    "rc_throttle",
    "aux1_sa",
    "aux2_sb",
    "aux3_sc",
    "aux4_sd",
    "vbat_v",
    "amps",
    "mah",
    "armed",
)


# ---------- payload decoders ----------


def decode_range(p: bytes) -> int | None:
    """MSP_SONAR_ALTITUDE: i32 cm. Negative = no reading (-1 out of range, -2 failure)."""
    if len(p) < 4:
        return None
    value = struct.unpack_from("<i", p)[0]
    if value < 0:
        return None
    return value


def decode_altitude(p: bytes) -> tuple[int, int] | None:
    """MSP_ALTITUDE: altitude estimate i32 cm, then vertical speed i16 cm/s."""
    if len(p) < 6:
        return None
    alt_cm, vario_cms = struct.unpack_from("<ih", p)
    return alt_cm, vario_cms


def decode_motors(p: bytes) -> list[int] | None:
    """MSP_MOTOR: one u16 per motor (Betaflight sends 8); the first 4 are ours."""
    if len(p) < 2 * MOTORS:
        return None
    return list(struct.unpack_from(f"<{MOTORS}H", p))


def decode_analog(p: bytes) -> dict | None:
    """MSP_ANALOG: mAh u16 at 1, amperage i16 (0.01 A) at 5, voltage u16 (0.01 V) at 7."""
    if len(p) < 9:
        return None
    mah = struct.unpack_from("<H", p, 1)[0]
    amps = struct.unpack_from("<h", p, 5)[0] / 100
    vbat = struct.unpack_from("<H", p, 7)[0] / 100
    return {"vbat_v": vbat, "amps": amps, "mah": mah}


def decode_rc(p: bytes) -> list[int] | None:
    if len(p) < 2 * RC_CHANNELS:
        return None
    return list(struct.unpack_from(f"<{RC_CHANNELS}H", p))


def decode_attitude(p: bytes) -> dict | None:
    """MSP_ATTITUDE: roll and pitch i16 in 0.1 deg, heading i16 in deg."""
    if len(p) < 6:
        return None
    a = msp.decode(msp.MSP_ATTITUDE, p)
    return {"roll": a["roll_deg"], "pitch": a["pitch_deg"], "heading": a["yaw_deg"]}


# ---------- the latest values ----------


class Values:
    """The latest value of each reading, with the time it arrived."""

    def __init__(self, start: float):
        self.start = start
        self.lock = threading.Lock()
        self.data: dict[str, object] = {}
        self.when: dict[str, float] = {}
        self.counts: dict[str, int] = {}
        self.timeouts = 0
        self.bad_replies = 0
        self.port_error: str | None = None

    def forget(self) -> None:
        """Drop every value: after a USB loss none of them is current."""
        with self.lock:
            self.data.clear()
            self.when.clear()

    def put(self, key: str, value, now: float) -> None:
        with self.lock:
            self.data[key] = value
            self.when[key] = now
            self.counts[key] = self.counts.get(key, 0) + 1

    def on_reply(self, cmd: int, payload: bytes, now: float) -> bool:
        """Store one reply. False when the payload is too short to decode."""
        if cmd == msp.MSP_ATTITUDE:
            value = decode_attitude(payload)
            key = "attitude"
        elif cmd == MSP_SONAR_ALTITUDE:
            if len(payload) < 4:
                return False
            # None is a valid answer: the sensor has no reading
            self.put("range", decode_range(payload), now)
            return True
        elif cmd == MSP_ALTITUDE:
            value = decode_altitude(payload)
            key = "altitude"
        elif cmd == MSP_MOTOR:
            value = decode_motors(payload)
            key = "motors"
        elif cmd == msp.MSP_RC:
            value = decode_rc(payload)
            key = "rc"
        elif cmd == msp.MSP_ANALOG:
            value = decode_analog(payload)
            key = "analog"
        elif cmd == msp.MSP_STATUS:
            if len(payload) < 10:
                return False
            value = msp.decode_status(payload)
            key = "status"
        else:
            return False
        if value is None:
            return False
        self.put(key, value, now)
        return True

    def snapshot(self, now: float) -> dict:
        """The JSON the page reads: values, their age in ms (None = never) and rates."""
        with self.lock:
            data = dict(self.data)
            when = dict(self.when)
            counts = dict(self.counts)
            timeouts = self.timeouts
            bad = self.bad_replies
            port_error = self.port_error
        elapsed = max(now - self.start, 1e-6)
        ages = {}
        for key in (
            "attitude",
            "range",
            "altitude",
            "motors",
            "rc",
            "analog",
            "status",
        ):
            if key in when:
                ages[key] = round((now - when[key]) * 1000)
            else:
                ages[key] = None
        rates = {key: round(n / elapsed, 1) for key, n in counts.items()}
        altitude = data.get("altitude")
        analog = data.get("analog")
        status = data.get("status")
        out = {
            "source": "usb",
            "t": round(now - self.start, 2),
            "ages_ms": ages,
            "rates_hz": rates,
            "attitude": data.get("attitude"),
            "range_cm": data.get("range"),
            "alt_cm": None,
            "vario_cms": None,
            "motors": data.get("motors"),
            "rc": data.get("rc"),
            "vbat_v": None,
            "amps": None,
            "mah": None,
            "armed": None,
            "arming_disable_flags": None,
            "timeouts": timeouts,
            "bad_replies": bad,
            "port_error": port_error,
        }
        if altitude is not None:
            out["alt_cm"], out["vario_cms"] = altitude
        if analog is not None:
            out["vbat_v"] = analog["vbat_v"]
            out["amps"] = analog["amps"]
            out["mah"] = analog["mah"]
        if status is not None:
            out["armed"] = status["armed"]
            out["arming_disable_flags"] = status.get("arming_disable_flags")
        return out


def csv_row(snap: dict) -> list:
    """One CSV row from a snapshot; empty cells for values never received."""

    def num(v):
        if v is None:
            return ""
        return v

    if snap.get("port_error"):
        # FC USB lost: the values are only the last ones received, so the row
        # keeps the time and leaves every reading empty.
        return [snap["t"]] + [""] * (len(CSV_FIELDS) - 1)
    att = snap["attitude"] or {}
    motors = snap["motors"] or [None] * MOTORS
    rc = snap["rc"] or [None] * RC_CHANNELS
    armed = snap["armed"]
    if armed is None:
        armed_cell = ""
    elif armed:
        armed_cell = 1
    else:
        armed_cell = 0
    return [
        snap["t"],
        num(att.get("roll")),
        num(att.get("pitch")),
        num(att.get("heading")),
        num(snap["range_cm"]),
        num(snap["alt_cm"]),
        num(snap["vario_cms"]),
        *[num(m) for m in motors],
        *[num(c) for c in rc],
        num(snap["vbat_v"]),
        num(snap["amps"]),
        num(snap["mah"]),
        armed_cell,
    ]


# ---------- the USB poll loop ----------


class Poller:
    """Sends one read-only request at a time and waits for its answer."""

    def __init__(self, ser, values: Values):
        self.ser = ser
        self.values = values
        self.parser = msp.Parser()
        self.next_due = {cmd: 0.0 for cmd, _ in POLLS}

    def due(self, now: float) -> int | None:
        """The most overdue command, or None when none is due."""
        best = None
        best_late = -1.0
        for cmd, _period in POLLS:
            late = now - self.next_due[cmd]
            if late >= 0 and late > best_late:
                best = cmd
                best_late = late
        return best

    def exchange(self, cmd: int) -> None:
        if cmd not in READ_ONLY:
            raise ValueError(f"MSP {cmd} is not a read-only command of this tool")
        self.ser.write(msp.encode_request(cmd))
        deadline = time.monotonic() + REPLY_TIMEOUT_S
        while time.monotonic() < deadline:
            for frame in self.parser.feed(self.ser.read(256)):
                if frame.cmd != cmd:
                    continue
                if frame.direction != ">":
                    self.values.bad_replies += 1
                    return
                if not self.values.on_reply(cmd, frame.payload, time.monotonic()):
                    self.values.bad_replies += 1
                return
        self.values.timeouts += 1

    def step(self) -> None:
        now = time.monotonic()
        cmd = self.due(now)
        if cmd is None:
            time.sleep(0.002)
            return
        period = dict(POLLS)[cmd]
        self.next_due[cmd] = now + period
        self.exchange(cmd)


# ---------- page server ----------


def start_page(values: Values, port: int) -> ThreadingHTTPServer:
    """The dashboard on 127.0.0.1 only (stdlib, no downloads)."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                body = PAGE_FILE.read_bytes()
                kind = "text/html; charset=utf-8"
            elif path == "/data.json":
                body = json.dumps(values.snapshot(time.monotonic())).encode()
                kind = "application/json"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def csv_path(when: float) -> pathlib.Path:
    stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(when))
    return RESULTS_DIR / f"sensor_dash_{stamp}.csv"


RECONNECT_PERIOD_S = 1.0


def fc_port_now(fixed: str | None) -> str | None:
    """The FC serial port if it is plugged in now (by USB ID), else None."""
    from fc_cli import FC_USB_ID
    from serial.tools import list_ports

    if fixed:
        if pathlib.Path(fixed).exists():
            return fixed
        return None
    for p in list_ports.comports():
        if (p.vid, p.pid) == FC_USB_ID:
            return p.device
    return None


def open_fc(fixed: str | None):
    """Open the FC port, or None when it is not there (yet)."""
    import serial

    name = fc_port_now(fixed)
    if name is None:
        return None
    ser = None
    try:
        ser = serial.Serial(name, 115200, timeout=0.002)
        ser.reset_input_buffer()
    except (serial.SerialException, OSError, termios.error):
        # The port can vanish again while the USB re-enumerates.
        if ser is not None:
            try:
                ser.close()
            except (serial.SerialException, OSError, termios.error):
                pass
        return None
    return ser


def service_link(
    poller, values, fixed: str | None, now: float, next_retry: float
) -> float:
    """One step of the USB link: poll the FC, or retry the port while it is lost.

    Returns the time of the next reconnect attempt.
    """
    import serial

    if poller.ser is None:
        if now >= next_retry:
            next_retry = now + RECONNECT_PERIOD_S
            ser = open_fc(fixed)
            if ser is not None:
                poller.ser = ser
                poller.parser = msp.Parser()
                values.port_error = None
                print(f"\nFC back on {ser.port}.")
        return next_retry
    try:
        poller.step()
    except (serial.SerialException, OSError, termios.error) as exc:
        values.port_error = str(exc) or type(exc).__name__
        values.forget()
        print(f"\nFC USB connection lost: {exc}. Waiting for it to come back.")
        try:
            poller.ser.close()
        except (serial.SerialException, OSError, termios.error):
            pass
        poller.ser = None
        next_retry = now
    return next_retry


def run(args) -> None:
    ser = open_fc(args.fc_port)
    if ser is None:
        print("Waiting for the flight controller on USB (STM32 0483:5740)...")
    try:
        while ser is None:
            time.sleep(RECONNECT_PERIOD_S)
            ser = open_fc(args.fc_port)
    except KeyboardInterrupt:
        print("\nStopped before the FC was found. No CSV written.")
        return
    values = Values(time.monotonic())
    server = start_page(values, args.port)
    path = csv_path(time.time())
    RESULTS_DIR.mkdir(exist_ok=True)
    print(f"FC on {ser.port}. Dashboard: http://127.0.0.1:{args.port}")
    print(f"Recording to {path}. Ctrl+C to stop. Props off.")
    poller = Poller(ser, values)
    next_row = time.monotonic()
    next_print = time.monotonic()
    next_retry = 0.0
    try:
        with open(path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(CSV_FIELDS)
            while True:
                if poller.ser is None:
                    time.sleep(0.05)
                next_retry = service_link(
                    poller, values, args.fc_port, time.monotonic(), next_retry
                )
                now = time.monotonic()
                if now >= next_row:
                    next_row = now + 0.1
                    writer.writerow(csv_row(values.snapshot(now)))
                    f.flush()
                if now >= next_print:
                    next_print = now + 1.0
                    s = values.snapshot(now)
                    att = s["attitude"] or {}
                    if s.get("port_error"):
                        print(
                            "\rFC USB LOST, waiting for it to come back (CSV rows left empty)   ",
                            end="",
                            flush=True,
                        )
                        continue
                    print(
                        f"\rroll {att.get('roll', '-')}  pitch {att.get('pitch', '-')}  "
                        f"heading {att.get('heading', '-')}  range {s['range_cm']} cm  "
                        f"vbat {s['vbat_v']} V  timeouts {s['timeouts']}   ",
                        end="",
                        flush=True,
                    )
    except KeyboardInterrupt:
        print()
    finally:
        server.shutdown()
        if poller.ser is not None:
            poller.ser.close()
        print(f"CSV: {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8090, help="page port (127.0.0.1)")
    ap.add_argument(
        "--fc-port",
        help="FC serial port (default: found by USB ID, which survives a re-plug; if you give one, use /dev/serial/by-id/..., since ttyACM numbers can change)",
    )
    run(ap.parse_args())


if __name__ == "__main__":
    main()
