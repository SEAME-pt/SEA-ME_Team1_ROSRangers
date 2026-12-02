"""Unit tests of sequence_checks, make sim-sequence's logic (no ROS, no PX4)."""

import json
import math

import pytest
from sim_smoke import sequence_checks as qc

LEVEL = qc.Step("level", 0.5, 0.0, 0.0, 0.0)


def steps_text(rows, rate_hz=50):
    return json.dumps({"rate_hz": rate_hz, "steps": rows})


def row(name="level", seconds=1.0, roll=0.0, pitch=0.0, yaw_rate=0.0):
    return {
        "name": name,
        "seconds": seconds,
        "roll_deg": roll,
        "pitch_deg": pitch,
        "yaw_rate_dps": yaw_rate,
    }


def test_load_steps_reads_what_run1_steps_writes():
    rate_hz, steps = qc.load_steps(steps_text([row("roll +300", 1.0, roll=1.68)]))
    assert rate_hz == 50.0
    assert steps == [qc.Step("roll +300", 1.0, 1.68, 0.0, 0.0)]


@pytest.mark.parametrize(
    "text",
    [
        "[]",
        steps_text([]),
        steps_text([row()], rate_hz=0),
        steps_text([row()], rate_hz=True),
        steps_text([row(seconds=0)]),
        steps_text([row(roll=float("nan"))]),
        steps_text([{"name": "level", "seconds": 1.0}]),
        steps_text([row(pitch=True)]),
    ],
)
def test_load_steps_refuses_a_bad_file(text):
    with pytest.raises(ValueError):
        qc.load_steps(text)


def test_step_at_walks_the_steps_and_ends():
    steps = [qc.Step("a", 2.0, 0, 0, 0), qc.Step("b", 1.0, 0, 0, 0)]
    assert qc.step_at(steps, 0.0) == 0
    assert qc.step_at(steps, 1.99) == 0
    assert qc.step_at(steps, 2.0) == 1
    assert qc.step_at(steps, 3.0) is None
    assert qc.total_seconds(steps) == 3.0


def test_setpoint_message_is_what_flight_interface_parses():
    step = qc.Step("roll", 1.0, 1.5, -2.0, 10.0)
    message = qc.setpoint_message(step, 0.73)
    assert message == {
        "roll": 1.5,
        "pitch": -2.0,
        "yaw_rate": 10.0,
        "throttle": 0.73,
        "active": True,
        "reason": "ok",
    }


def test_capped_keeps_the_guards_limits():
    assert qc.capped("yaw_rate", -75.0) == -45.0
    assert qc.capped("yaw_rate", 670.0) == 45.0
    assert qc.capped("roll", 1.68) == 1.68
    assert qc.capped("pitch", -20.0) == -15.0


def test_changes_are_per_axis_and_capped():
    steps = [
        LEVEL,
        qc.Step("roll +", 1.0, 1.68, 0.0, 0.0),
        LEVEL,
        qc.Step("yaw +300", 1.0, 0.0, 0.0, -75.0),
        qc.Step("yaw +1000", 1.0, 0.0, 0.0, -670.0),
        LEVEL,
    ]
    found = [(c.index, c.axis, c.before, c.after) for c in qc.changes(steps)]
    # yaw +300 and +1000 are both -45 after the cap: no change between them
    assert found == [
        (1, "roll", 0.0, 1.68),
        (2, "roll", 1.68, 0.0),
        (3, "yaw_rate", 0.0, -45.0),
        (5, "yaw_rate", -45.0, 0.0),
    ]


def test_first_reach_rising_and_falling():
    samples = [(0.0, 0.0), (0.01, 20.0), (0.02, 41.0), (0.03, 45.0)]
    assert qc.first_reach(samples, 0.0, 1.0, 0.0, 45.0) == pytest.approx(0.02)
    falling = [(1.0, 45.0), (1.02, 10.0), (1.04, 4.0)]
    assert qc.first_reach(falling, 1.0, 2.0, 45.0, 0.0) == pytest.approx(0.04)
    # outside the window, or never reached
    assert qc.first_reach(samples, 0.025, 0.03, 0.0, 45.0) is None
    assert qc.first_reach(samples[:2], 0.0, 1.0, 0.0, 45.0) is None


def test_euler_from_quaternion_inverts_px4s_order():
    half = math.radians(10.0) / 2.0
    roll, pitch, yaw = qc.euler_from_quaternion(math.cos(half), math.sin(half), 0, 0)
    assert math.degrees(roll) == pytest.approx(10.0)
    assert pitch == pytest.approx(0.0)
    assert yaw == pytest.approx(0.0)
    roll, pitch, yaw = qc.euler_from_quaternion(math.cos(half), 0, math.sin(half), 0)
    assert math.degrees(pitch) == pytest.approx(10.0)
    # rounding past +-1 is clamped, not a math domain error
    _, pitch, _ = qc.euler_from_quaternion(0.7072, 0, 0.7072, 0)
    assert math.degrees(pitch) == pytest.approx(90.0)
    _, pitch, _ = qc.euler_from_quaternion(0.7072, 0, -0.7072, 0)
    assert math.degrees(pitch) == pytest.approx(-90.0)


def test_flu_from_frd_flips_pitch_and_yaw_rate():
    assert qc.flu_from_frd(3.0, -5.0, 10.0) == (3.0, 5.0, -10.0)


def sends_for(steps, rate_hz=50.0, t0=100.0):
    """(t, step index) at rate_hz, as play() sends them."""
    sends = []
    tick = 0
    while True:
        elapsed = tick / rate_hz
        index = qc.step_at(steps, elapsed)
        if index is None:
            return sends
        sends.append((t0 + elapsed, index))
        tick = tick + 1


def test_timings_times_each_change_to_px4_and_the_drone():
    steps = [LEVEL, qc.Step("roll +", 1.0, 10.0, 0.0, 0.0), LEVEL]
    sends = sends_for(steps)
    # PX4 gets the step 20 ms after its first send (100.5), the drone is at
    # 90 % 150 ms after; back to level 20 ms and 200 ms after 101.5
    received = {"roll": [(100.0, 0.0), (100.52, 10.0), (101.52, 0.0)]}
    response = {"roll": [(100.6, 5.0), (100.65, 9.5), (101.6, 5.0), (101.7, 0.5)]}
    rows = qc.timings(steps, sends, received, response)
    assert [(c.axis, c.after) for c, _, _ in rows] == [("roll", 10.0), ("roll", 0.0)]
    assert rows[0][1] == pytest.approx(20.0)
    assert rows[0][2] == pytest.approx(150.0)
    assert rows[1][1] == pytest.approx(20.0)
    assert rows[1][2] == pytest.approx(200.0)
    assert qc.received_check(rows).ok
    table = qc.timing_table(rows)
    assert "| roll + | roll | +0.00 | +10.00 | 20.0 | 150.0 |" in table
    assert "to PX4: median 20.0 ms, max 20.0 ms over 2 of 2 changes" in table


def test_a_change_never_sent_or_never_received_fails():
    steps = [LEVEL, qc.Step("pitch +", 1.0, 0.0, 5.0, 0.0)]
    sends = [(100.0, 0)]  # the pitch step was never sent
    rows = qc.timings(steps, sends, {}, {})
    assert rows[0][1:] == (None, None)
    check = qc.received_check(rows)
    assert not check.ok
    assert "pitch + pitch" in check.detail
    assert "response: no change reached" in qc.timing_table(rows)
    assert not qc.received_check([]).ok


def test_median():
    assert qc.median([3, 1, 2]) == 2
    assert qc.median([4, 1, 2, 3]) == 2.5
    assert qc.median([]) is None


def test_send_rate_check():
    steps = [qc.Step("level", 1.0, 0, 0, 0)]
    assert qc.send_rate_check(sends_for(steps)).ok
    slow = sends_for(steps, rate_hz=40.0)
    assert not qc.send_rate_check(slow).ok
    assert not qc.send_rate_check([(1.0, 0)]).ok
    assert not qc.send_rate_check([(1.0, 0), (1.0, 0)]).ok


def test_airborne_check():
    assert qc.airborne_check([(0.0, 2.0), (1.0, 1.4)]).ok
    assert not qc.airborne_check([(0.0, 2.0), (1.0, 0.3)]).ok
    assert not qc.airborne_check([]).ok
    assert not qc.airborne_check([(0.0, float("nan"))]).ok
