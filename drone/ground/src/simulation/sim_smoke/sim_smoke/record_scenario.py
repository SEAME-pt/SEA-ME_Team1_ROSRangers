#!/usr/bin/env python3
"""sim_record_scenario: records a live webcam gesture run in PX4 SITL (SIM ONLY, #202).

make sim-record runs it in its own container once the px4 container is
healthy (sim_start.sh has armed PX4, taken off and switched to Offboard: the
operator's step, never a gesture). Unlike make sim-smoke it sends no gesture:
the operator flies the simulated drone from the webcam through the whole
chain (gesture_node -> intent_node -> mission_node -> controller_node ->
flight_interface, px4 backend) while this records it:

    a rosbag of the chain and PX4's topics, for RECORD_SEC seconds (or until
    Ctrl+C / docker stop), then record_checks judges the run and summary.md
    goes next to the bag

in $LOG_DIR/sim-record/<start time>/. Exit code 0 only if every check passed
(each move shown, speeds within the limits, a hand loss with zero and hover,
no arming during the recording, the rosbag written).

    sim_record_scenario [--out DIR] [--duration SEC]
"""

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime

import rclpy
from geometry_msgs.msg import TwistStamped
from px4_msgs.msg import VehicleLocalPosition, VehicleStatus
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String

from sim_smoke import record_checks as rc
from sim_smoke import smoke_checks as sc
from sim_smoke.smoke_scenario import BAG_TOPICS

DEFAULT_DURATION_SEC = 180.0
PROGRESS_SEC = 10.0  # a status line this often while recording
BAG_STOP_TIMEOUT_SEC = 15.0


class Recorder(Node):
    """Keeps what the chain sends; publishes nothing."""

    def __init__(self):
        super().__init__("sim_record_scenario")
        self.lock = threading.Lock()
        self.intents = []  # (receive time, intent, reason)
        self.targets = []  # (header.stamp, (vx, vy, vz, wz))
        self.velocities = []  # (receive time, (v_north, v_east, v_down))
        self.positions = []  # (receive time, (north, east, down, heading))
        self.mask = None  # /flight/state's mask, the latest one
        self.arming = []  # (receive time, arming_state)
        self.mission = {}

        best_effort = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        self.create_subscription(String, "/gesture/intent", self._on_intent, 10)
        self.create_subscription(
            TwistStamped, "/mission/velocity_target", self._on_target, 10
        )
        self.create_subscription(String, "/mission/state", self._on_mission, 10)
        self.create_subscription(String, "/flight/state", self._on_flight, 10)
        self.create_subscription(
            VehicleLocalPosition,
            "/fmu/out/vehicle_local_position_v1",
            self._on_position,
            best_effort,
        )
        self.create_subscription(
            VehicleStatus, "/fmu/out/vehicle_status_v1", self._on_status, best_effort
        )

    def now(self):
        """Wall clock (s), the clock mission_node stamps with."""
        return self.get_clock().now().nanoseconds / 1e9

    def _on_intent(self, msg):
        data = parse_json(msg.data)
        with self.lock:
            self.intents.append((self.now(), data.get("intent"), data.get("reason")))

    def _on_target(self, msg):
        t = msg.twist
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec / 1e9
        with self.lock:
            self.targets.append(
                (stamp, (t.linear.x, t.linear.y, t.linear.z, t.angular.z))
            )

    def _on_mission(self, msg):
        with self.lock:
            self.mission = parse_json(msg.data)

    def _on_flight(self, msg):
        mask = parse_json(msg.data).get("mask")
        with self.lock:
            self.mask = mask

    def _on_position(self, msg):
        t = self.now()
        with self.lock:
            self.velocities.append((t, (msg.vx, msg.vy, msg.vz)))
            self.positions.append((t, (msg.x, msg.y, msg.z, msg.heading)))

    def _on_status(self, msg):
        with self.lock:
            self.arming.append((self.now(), msg.arming_state))

    def snapshot(self):
        """Copies of every list and the mask, taken under the lock."""
        with self.lock:
            return (
                list(self.intents),
                list(self.targets),
                list(self.velocities),
                list(self.positions),
                self.mask,
                list(self.arming),
            )

    def status(self):
        """One line: mission mode and the latest intent."""
        with self.lock:
            mode = self.mission.get("mode", "?")
            if self.intents:
                _t, intent, reason = self.intents[-1]
            else:
                intent = "none yet"
                reason = "-"
        return f"mission {mode}, intent {intent} ({reason})"


def parse_json(text):
    """A JSON object as a dict; anything else as {}."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {}
    if isinstance(data, dict):
        return data
    return {}


def say(text):
    print(f"[sim-record] {text}", flush=True)


def record(node, duration, stop):
    """Waits for the end of the recording: `duration` seconds or `stop` set
    (SIGINT, SIGTERM). Prints a status line every PROGRESS_SEC."""
    start = time.monotonic()
    next_line = start
    while not stop.is_set():
        elapsed = time.monotonic() - start
        if elapsed >= duration:
            say(f"{duration:.0f} s recorded")
            return
        if time.monotonic() >= next_line:
            say(f"{elapsed:.0f} of {duration:.0f} s: {node.status()}")
            next_line += PROGRESS_SEC
        stop.wait(0.2)
    say(f"stopped after {time.monotonic() - start:.0f} s")


def stop_process(proc):
    """SIGINT, so ros2 bag closes the bag; killed if it hangs."""
    if proc.poll() is not None:
        return
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=BAG_STOP_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        proc.kill()


def bag_files(folder):
    """{name: size in bytes} of the files in `folder`; {} if it is missing."""
    if not os.path.isdir(folder):
        return {}
    sizes = {}
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            sizes[name] = os.path.getsize(path)
    return sizes


def run(argv=None):
    """The whole recording; returns the exit code (main() exits with it)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    default_out = os.path.join(os.environ.get("LOG_DIR", "/tmp"), "sim-record", stamp)
    parser.add_argument("--out", default=default_out)
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SEC)
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    bag_dir = os.path.join(args.out, "bag")

    # Our own handlers: Ctrl+C or docker stop ends the recording, and the bag
    # and the summary are still written (rclpy's would shut down at once).
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    node = Recorder()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spinner = threading.Thread(target=executor.spin, daemon=True)
    spinner.start()

    bag = subprocess.Popen(
        ["ros2", "bag", "record", "-o", bag_dir, *BAG_TOPICS],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # the terminal's Ctrl+C reaches only us
    )
    say(f"recording to {args.out} for {args.duration:.0f} s (Ctrl+C stops it early)")
    say("fly it: open hands to engage, then forward, backward, left, right,")
    say("descend, each held 3 s or more, and drop the hand while moving")
    say("(hover) for 7 s or more, in the air")
    try:
        record(node, args.duration, stop)
    finally:
        # The end and the samples before the bag stops: stopping it can take
        # up to BAG_STOP_TIMEOUT_SEC, and on Ctrl+C the chain stops meanwhile.
        end = node.now()
        samples = node.snapshot()
        running_at_stop = bag.poll() is None
        stop_process(bag)

    intents, targets, velocities, positions, mask, arming = samples
    checks = rc.all_checks(intents, targets, velocities, positions, mask, arming, end)
    checks.append(rc.bag_check(running_at_stop, bag_files(bag_dir)))
    text = sc.summary(checks, title=f"make sim-record {stamp} (#202)")
    with open(os.path.join(args.out, "summary.md"), "w") as f:
        f.write(text + "\n")
    print("\n" + text, flush=True)
    say(f"rosbag and summary: {args.out}")

    # Stop the spin thread before anything is destroyed (as smoke_scenario).
    rclpy.try_shutdown()
    executor.shutdown()
    spinner.join(timeout=5)
    node.destroy_node()
    if checks and all(c.ok for c in checks):
        return 0
    return 1


def main(argv=None):
    """Entry point (sim_record_scenario)."""
    code = run(argv)
    sys.stdout.flush()
    sys.exit(code)


if __name__ == "__main__":
    main()
