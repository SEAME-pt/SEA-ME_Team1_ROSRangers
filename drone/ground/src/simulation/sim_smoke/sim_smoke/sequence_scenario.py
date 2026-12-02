#!/usr/bin/env python3
"""sim_sequence_scenario: sim-to-real run 1, PX4 SITL (SIM ONLY, #244).

make sim-sequence runs it in its own container once the px4 container is
healthy (PX4 armed in Offboard at the take-off height). The controller and
mission_node do not run: this scenario is the only publisher on
/control/attitude_setpoint, so flight_interface (px4 backend) flies exactly
the sequence. Until the first send flight_interface has no setpoint and sends
neutral: PX4 holds the point itself (ADR-025 F19).

    the steps file (logs/sim-sequence/steps.json, written by
    drone/tools/sim2real/run1_steps.py: the same sequence as runs 2 and 3, in
    degrees) -> each step at 50 Hz on /control/attitude_setpoint, with the
    hover throttle (mask 15) -> stop sending: flight_interface goes neutral

Recorded, on the wall clock every container shares:
  * sends.csv     what this scenario sent (FLU, before the guard's caps)
  * px4_in.csv    what flight_interface sent PX4
                  (/fmu/in/vehicle_attitude_setpoint_v1), in FLU degrees
  * response.csv  how the drone answered (/fmu/out/vehicle_odometry): roll,
                  pitch (deg), yaw rate (deg/s), FLU, and the height (m)
  * summary.md    the checks (sequence_checks.py) and one timing row per change
Written to $LOG_DIR/sim-sequence/<start time>/. Exit code 0 only if every
check passed.

    sim_sequence_scenario [--steps FILE] [--out DIR]
"""

import argparse
import json
import math
import os
import sys
import threading
import time
from datetime import datetime

import rclpy
from px4_msgs.msg import VehicleAttitudeSetpoint, VehicleOdometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter_client import AsyncParameterClient
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

from sim_smoke import sequence_checks as qc
from sim_smoke import smoke_checks as sc

FLIGHT_INTERFACE = "flight_interface"  # its hover_throttle is the one PX4 flies on
PARAM_TIMEOUT_SEC = 5.0
READY_TIMEOUT_SEC = 60.0  # px4 is already healthy when this starts
SETTLE_SEC = 2.0  # neutral (PX4's hold) before the first send
AFTER_SEC = 2.0  # recorded after the last send


class Recorder(Node):
    """Publishes the setpoints; keeps /flight/state, PX4's input and the
    drone's odometry. Times are wall-clock seconds (time.time())."""

    def __init__(self):
        super().__init__("sim_sequence_scenario")
        self.lock = threading.Lock()
        self.flight = {}
        self.px4_in = []  # (t, roll, pitch, yaw_rate, thrust) FLU deg, deg/s
        self.response = []  # (t, roll, pitch, yaw_rate, height) FLU deg, deg/s, m

        best_effort = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        self.setpoint = self.create_publisher(String, "/control/attitude_setpoint", 10)
        self.create_subscription(String, "/flight/state", self._on_flight, 10)
        self.create_subscription(
            VehicleAttitudeSetpoint,
            "/fmu/in/vehicle_attitude_setpoint_v1",
            self._on_px4_in,
            best_effort,
        )
        self.create_subscription(
            VehicleOdometry, "/fmu/out/vehicle_odometry", self._on_odometry, best_effort
        )
        self.params = AsyncParameterClient(self, FLIGHT_INTERFACE)

    def _on_flight(self, msg):
        try:
            data = json.loads(msg.data)
        except json.JSONDecodeError:
            return
        if isinstance(data, dict):
            self.flight = data

    def _on_px4_in(self, msg):
        w, x, y, z = msg.q_d
        roll, pitch, _ = qc.euler_from_quaternion(w, x, y, z)
        roll, pitch, yaw_rate = qc.flu_from_frd(
            math.degrees(roll), math.degrees(pitch), math.degrees(msg.yaw_sp_move_rate)
        )
        thrust = -msg.thrust_body[2]
        with self.lock:
            self.px4_in.append((time.time(), roll, pitch, yaw_rate, thrust))

    def _on_odometry(self, msg):
        w, x, y, z = msg.q
        roll, pitch, _ = qc.euler_from_quaternion(w, x, y, z)
        roll, pitch, yaw_rate = qc.flu_from_frd(
            math.degrees(roll),
            math.degrees(pitch),
            math.degrees(msg.angular_velocity[2]),
        )
        height = -msg.position[2]  # NED: z down
        with self.lock:
            self.response.append((time.time(), roll, pitch, yaw_rate, height))

    def send(self, step, throttle):
        message = qc.setpoint_message(step, throttle)
        self.setpoint.publish(String(data=json.dumps(message)))

    def samples(self, rows, column, t0, t1):
        """(t, value) of one column of the recorded rows between t0 and t1."""
        with self.lock:
            return [(row[0], row[column]) for row in rows if t0 <= row[0] <= t1]


def wait_future(future, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if future.done():
            return future.result()
        time.sleep(0.02)
    return None


def hover_throttle(node):
    """flight_interface's hover_throttle, or None if it does not answer."""
    if not node.params.wait_for_services(timeout_sec=PARAM_TIMEOUT_SEC):
        return None
    reply = wait_future(
        node.params.get_parameters(["hover_throttle"]), PARAM_TIMEOUT_SEC
    )
    if reply is None or not reply.values:
        return None
    return reply.values[0].double_value


def say(text):
    print(f"[sim-sequence] {text}", flush=True)


def wait_for(what, condition, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    say(f"timed out after {timeout:.0f} s waiting for {what}")
    return False


def play(node, rate_hz, steps, throttle):
    """Send each step at rate_hz on a fixed grid. Returns the sends as
    (t, step index)."""
    sends = []
    period = 1.0 / rate_hz
    start = time.monotonic()
    tick = 0
    while True:
        elapsed = time.monotonic() - start
        index = qc.step_at(steps, elapsed)
        if index is None:
            return sends
        node.send(steps[index], throttle)
        sends.append((time.time(), index))
        tick = tick + 1
        # The next tick on the grid start + tick * period, so a late tick does
        # not shift every later one. Example: 50 Hz, tick 3 -> start + 0.06 s.
        wait = start + tick * period - time.monotonic()
        if wait > 0:
            time.sleep(wait)


def run_scenario(node, rate_hz, steps):
    """Returns (checks, notes, sends, window)."""
    notes = []
    ready = wait_for(
        "/flight/state: link ok, PX4 armed in Offboard, mask 15",
        lambda: node.flight.get("link_ok") is True
        and node.flight.get("override_active") is True,
        READY_TIMEOUT_SEC,
    )
    if not ready:
        return (
            [sc.Check("ready", False, f"flight {node.flight or 'none'}")],
            notes,
            [],
            None,
        )
    mask = node.flight.get("mask")
    if mask != 15:
        # Every axis and the throttle are the sequence's: under 8 or 11 the
        # px4 backend's simulated pilot would fly the others (F2)
        return (
            [sc.Check("mask", False, f"mask {mask}: run 1 needs 15")],
            notes,
            [],
            None,
        )
    throttle = hover_throttle(node)
    if throttle is None or throttle <= 0.0:
        return (
            [sc.Check("hover throttle", False, f"flight_interface's is {throttle}")],
            notes,
            [],
            None,
        )
    notes.append(f"hover throttle {throttle} (flight_interface)")
    time.sleep(SETTLE_SEC)
    t_start = time.time()
    say(
        f"playing {len(steps)} steps, {qc.total_seconds(steps):.1f} s at {rate_hz:.0f} Hz"
    )
    sends = play(node, rate_hz, steps, throttle)
    t_end = time.time()
    say("sequence done: no more sends, flight_interface goes neutral")
    time.sleep(AFTER_SEC)
    return [], notes, sends, (t_start, t_end)


def write_csv(path, header, rows, digits=4):
    with open(path, "w") as f:
        f.write(",".join(header) + "\n")
        for row in rows:
            cells = [f"{row[0]:.4f}"]
            for value in row[1:]:
                if isinstance(value, float):
                    cells.append(f"{value:.{digits}f}")
                else:
                    cells.append(str(value))
            f.write(",".join(cells) + "\n")


def judge(node, steps, sends, window):
    """The checks and the timing table of a played sequence."""
    t0, t1 = window
    received = {}
    response = {}
    for column, axis in enumerate(qc.AXES, start=1):
        received[axis] = node.samples(node.px4_in, column, t0, t1 + AFTER_SEC)
        response[axis] = node.samples(node.response, column, t0, t1 + AFTER_SEC)
    rows = qc.timings(steps, sends, received, response)
    checks = [
        qc.send_rate_check(sends),
        qc.received_check(rows),
        qc.airborne_check(node.samples(node.response, 4, t0, t1)),
    ]
    return checks, qc.timing_table(rows)


def run(argv=None):
    """The whole run; returns the exit code (main() exits with it)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    log_dir = os.environ.get("LOG_DIR", "/tmp")
    parser.add_argument(
        "--steps", default=os.path.join(log_dir, "sim-sequence", "steps.json")
    )
    parser.add_argument("--out", default=os.path.join(log_dir, "sim-sequence", stamp))
    args = parser.parse_args(argv)

    # The steps file first: a bad one leaves no empty <stamp>/ folder behind
    try:
        with open(args.steps) as f:
            rate_hz, steps = qc.load_steps(f.read())
    except (OSError, ValueError) as err:
        say(f"no valid steps file {args.steps}: {err}")
        return 1
    os.makedirs(args.out, exist_ok=True)

    rclpy.init()
    node = Recorder()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spinner = threading.Thread(target=executor.spin, daemon=True)
    spinner.start()

    checks, notes, sends, window = run_scenario(node, rate_hz, steps)
    table = ""
    if window is not None:
        checks, table = judge(node, steps, sends, window)
        notes.append(f"sequence (wall clock): {window[0]:.3f} to {window[1]:.3f}")
        clamped = [
            c for c in qc.changes(steps) if c.after != getattr(steps[c.index], c.axis)
        ]
        if clamped:
            notes.append(
                f"{len(clamped)} changes are beyond the guard's caps "
                f"(tilt {qc.TILT_CAP_DEG:.0f} deg, yaw rate "
                f"{qc.YAW_RATE_CAP_DPS:.0f} deg/s): timed against the capped value"
            )

    by_index = {index: step.name for index, step in enumerate(steps)}
    send_rows = []
    for t, index in sends:
        step = steps[index]
        send_rows.append((t, by_index[index], step.roll, step.pitch, step.yaw_rate))
    write_csv(os.path.join(args.out, "sends.csv"), ["t", "step", *qc.AXES], send_rows)
    with node.lock:
        px4_rows = list(node.px4_in)
        response_rows = list(node.response)
    write_csv(os.path.join(args.out, "px4_in.csv"), ["t", *qc.AXES, "thrust"], px4_rows)
    write_csv(
        os.path.join(args.out, "response.csv"), ["t", *qc.AXES, "height"], response_rows
    )

    text = sc.summary(checks, title=f"make sim-sequence {stamp} (#244 run 1)")
    if table:
        text += "\n\n" + table
    if notes:
        text += "\n\nMeasured, not judged:\n" + "\n".join(f"- {n}" for n in notes)
    with open(os.path.join(args.out, "summary.md"), "w") as f:
        f.write(text + "\n")
    print("\n" + text, flush=True)
    say(f"sends.csv, px4_in.csv, response.csv and summary: {args.out}")

    rclpy.try_shutdown()
    executor.shutdown()
    spinner.join(timeout=5)
    node.destroy_node()
    if checks and all(c.ok for c in checks):
        return 0
    return 1


def main(argv=None):
    """Entry point (sim_sequence_scenario)."""
    code = run(argv)
    sys.stdout.flush()
    sys.stderr.flush()
    sys.exit(code)


if __name__ == "__main__":
    main()
