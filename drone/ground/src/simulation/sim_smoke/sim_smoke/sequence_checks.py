"""Sim-to-real run 1 (make sim-sequence, #244), with NO ROS imports.

sequence_scenario.py sends the sim-to-real command sequence to
flight_interface (px4 backend) and records what PX4 gets and how the drone
answers; these functions hold the logic, so it is unit-tested on any machine.

The steps come from drone/tools/sim2real/run1_steps.py (the same sequence as
runs 2 and 3, turned into degrees by Betaflight's curve), written as JSON to
logs/sim-sequence/steps.json before the run. Values use the
/control/attitude_setpoint signs (ADR-025 C1.1, body FLU): roll + = right
side down, pitch + = nose down, yaw_rate + = turn left.

What is judged (pass/fail): the steps file is valid, the send rate, every
change of the command reached PX4, and the drone stayed airborne. What is
measured, not judged: for each change, the time from its first send to PX4's
input (/fmu/in/vehicle_attitude_setpoint_v1) and to the drone's response
(/fmu/out/vehicle_odometry), each at REACH_FRACTION of the way.
"""

import json
import math
from collections import namedtuple

from sim_smoke.smoke_checks import Check

AXES = ("roll", "pitch", "yaw_rate")
# flight_interface's guard caps (guard.py, ADR-025 F4): what PX4 can get at
# most. Copied, not imported: CI's sim-smoke-python job has only this package.
TILT_CAP_DEG = 15.0
YAW_RATE_CAP_DPS = 45.0
REACH_FRACTION = 0.9  # a change counts as reached at 90 % of the way
MIN_SEND_RATE_HZ = 45.0  # the sender aims at the steps file's 50 Hz
MIN_HEIGHT_M = 0.5  # the drone takes off to 2.0 m (sim_start.sh)

Step = namedtuple("Step", "name seconds roll pitch yaw_rate")
# One change of the command on one axis: the step it starts and the values
# before and after, both within the guard's caps.
Change = namedtuple("Change", "index step axis before after")


def load_steps(text):
    """The steps file (JSON text) -> (rate_hz, [Step]). Raises ValueError
    when it is not what run1_steps.py writes: no steps, a missing or
    non-finite number, or a step that is not held for a positive time."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("the steps file is not a JSON object")
    rate_hz = data.get("rate_hz")
    if not _finite(rate_hz) or rate_hz <= 0:
        raise ValueError(f"rate_hz {rate_hz!r} is not a positive number")
    rows = data.get("steps")
    if not isinstance(rows, list) or not rows:
        raise ValueError("no steps")
    steps = []
    for row in rows:
        values = [row.get(key) for key in ("seconds", "roll_deg", "pitch_deg")]
        values.append(row.get("yaw_rate_dps"))
        if not all(_finite(value) for value in values):
            raise ValueError(f"step {row.get('name')!r}: a missing or bad number")
        seconds, roll, pitch, yaw_rate = (float(value) for value in values)
        if seconds <= 0:
            raise ValueError(f"step {row.get('name')!r}: held {seconds} s")
        steps.append(Step(str(row.get("name")), seconds, roll, pitch, yaw_rate))
    return float(rate_hz), steps


def _finite(value):
    """A real number (a bool is not), not NaN or infinite."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


def total_seconds(steps):
    return sum(step.seconds for step in steps)


def step_at(steps, elapsed):
    """The index of the step active `elapsed` s after the start, or None once
    the sequence is over. Example: steps of 2 s and 1 s -> 0 at 1.9 s, 1 at
    2.0 s, None at 3.0 s."""
    end = 0.0
    for index, step in enumerate(steps):
        end = end + step.seconds
        if elapsed < end:
            return index
    return None


def setpoint_message(step, throttle):
    """The /control/attitude_setpoint dict flight_interface reads for a step
    (guard.parse_setpoint): the step's angles, the hover throttle (mask 15
    owns it), active."""
    return {
        "roll": step.roll,
        "pitch": step.pitch,
        "yaw_rate": step.yaw_rate,
        "throttle": throttle,
        "active": True,
        "reason": "ok",
    }


def capped(axis, value):
    """The value within the guard's cap for its axis. Example: yaw_rate
    -75 deg/s -> -45; roll 1.68 deg stays."""
    if axis == "yaw_rate":
        cap = YAW_RATE_CAP_DPS
    else:
        cap = TILT_CAP_DEG
    if value > cap:
        return cap
    if value < -cap:
        return -cap
    return value


def changes(steps):
    """Every change of the command, axis by axis, within the caps: a step
    whose capped value differs from the step before. The first step is
    compared with level (0). Example: level, roll +1.68, level -> two
    changes on roll (0 -> 1.68, 1.68 -> 0)."""
    out = []
    before = {axis: 0.0 for axis in AXES}
    for index, step in enumerate(steps):
        for axis in AXES:
            after = capped(axis, getattr(step, axis))
            if after != before[axis]:
                out.append(Change(index, step.name, axis, before[axis], after))
            before[axis] = after
    return out


def first_reach(samples, t0, t1, start, target, fraction=REACH_FRACTION):
    """Seconds from t0 to the first (t, value) sample in [t0, t1) that has
    moved `fraction` of the way from `start` to `target`, or None.

    Example: start 0, target 45, fraction 0.9 -> the first sample >= 40.5;
    start 45, target 0 -> the first sample <= 4.5."""
    threshold = start + fraction * (target - start)
    rising = target > start
    for t, value in samples:
        if t < t0 or t >= t1:
            continue
        if rising and value >= threshold:
            return t - t0
        if not rising and value <= threshold:
            return t - t0
    return None


def euler_from_quaternion(w, x, y, z):
    """(w, x, y, z) -> roll, pitch, yaw (rad), Z-Y-X, the inverse of
    flight_interface's px4_logic.quaternion_from_euler. Example:
    (0.9962, 0.0872, 0, 0) -> roll 10 deg, pitch 0, yaw 0."""
    roll = math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))
    sin_pitch = 2.0 * (w * y - z * x)
    # Rounding can push it just past +-1, where asin is undefined
    if sin_pitch > 1.0:
        sin_pitch = 1.0
    if sin_pitch < -1.0:
        sin_pitch = -1.0
    pitch = math.asin(sin_pitch)
    yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    return roll, pitch, yaw


def flu_from_frd(roll, pitch, yaw_rate):
    """PX4's FRD signs -> /control/attitude_setpoint's FLU signs (px4_logic):
    roll stays, pitch and yaw rate change sign. Example: PX4 pitch -5 deg
    (nose down in FRD) -> +5."""
    return roll, -pitch, -yaw_rate


def step_starts(sends):
    """{step index: time of its first send} from the sends rows (t, index)."""
    starts = {}
    for t, index in sends:
        if index not in starts:
            starts[index] = t
    return starts


def timings(steps, sends, received, response):
    """One row per change: (Change, ms to PX4's input, ms to the response),
    None when not reached before the next step starts. `received` and
    `response` map each axis to (t, value) samples in FLU degrees (deg/s for
    yaw_rate); `sends` is (t, step index) per send."""
    starts = step_starts(sends)
    rows = []
    for change in changes(steps):
        t0 = starts.get(change.index)
        if t0 is None:
            rows.append((change, None, None))
            continue
        t1 = starts.get(change.index + 1, t0 + steps[change.index].seconds)
        to_px4 = first_reach(
            received.get(change.axis, []), t0, t1, change.before, change.after
        )
        to_drone = first_reach(
            response.get(change.axis, []), t0, t1, change.before, change.after
        )
        rows.append((change, _ms(to_px4), _ms(to_drone)))
    return rows


def _ms(seconds):
    if seconds is None:
        return None
    return seconds * 1000.0


def median(values):
    """The median, or None for no values. Example: [3, 1, 2] -> 2."""
    ordered = sorted(values)
    count = len(ordered)
    if count == 0:
        return None
    middle = count // 2
    if count % 2 == 1:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def send_rate_check(sends):
    """The send rate over the run: sends per second between the first and
    the last send."""
    name = f"send rate (>= {MIN_SEND_RATE_HZ:.0f} Hz)"
    if len(sends) < 2:
        return Check(name, False, f"{len(sends)} sends")
    duration = sends[-1][0] - sends[0][0]
    if duration <= 0:
        return Check(name, False, "all sends at one time")
    rate = (len(sends) - 1) / duration
    return Check(name, rate >= MIN_SEND_RATE_HZ, f"{rate:.1f} Hz, {len(sends)} sends")


def received_check(rows):
    """Every change of the command reached PX4's input."""
    missing = [f"{c.step} {c.axis}" for c, to_px4, _ in rows if to_px4 is None]
    name = "every change reached PX4"
    if not rows:
        return Check(name, False, "no changes in the steps")
    if missing:
        return Check(name, False, f"{len(missing)} of {len(rows)} not: {missing}")
    return Check(name, True, f"{len(rows)} changes")


def airborne_check(heights):
    """The drone stayed above MIN_HEIGHT_M during the sequence."""
    name = f"airborne (height >= {MIN_HEIGHT_M} m)"
    values = [h for _, h in heights]
    if not values:
        return Check(name, False, "no height samples")
    if not all(math.isfinite(h) for h in values):
        return Check(name, False, "a non-finite height")
    lowest = min(values)
    highest = max(values)
    detail = f"{lowest:.2f} to {highest:.2f} m over {len(values)} samples"
    return Check(name, lowest >= MIN_HEIGHT_M, detail)


def timing_table(rows):
    """Markdown table of the timings and a median / max line per column."""
    lines = [
        "| Step | Axis | From | To | To PX4 (ms) | Response 90 % (ms) |",
        "|---|---|---|---|---|---|",
    ]
    for change, to_px4, to_drone in rows:
        lines.append(
            f"| {change.step} | {change.axis} | {change.before:+.2f} | "
            f"{change.after:+.2f} | {_text(to_px4)} | {_text(to_drone)} |"
        )
    for label, column in (("to PX4", 1), ("response", 2)):
        values = [row[column] for row in rows if row[column] is not None]
        if values:
            lines.append(
                f"\n{label}: median {median(values):.1f} ms, max "
                f"{max(values):.1f} ms over {len(values)} of {len(rows)} changes"
            )
        else:
            lines.append(f"\n{label}: no change reached")
    return "\n".join(lines)


def _text(ms):
    if ms is None:
        return "not reached"
    return f"{ms:.1f}"
