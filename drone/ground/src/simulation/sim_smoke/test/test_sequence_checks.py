"""Unit tests of sequence_checks, make sim-sequence's logic (no ROS, no PX4)."""

import json
import math
import pathlib
import sys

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


def test_first_reach_needs_a_crossing_not_a_value_already_past():
    # Thiago's example (#267 review): nothing moved, it was 0 ms before
    assert qc.first_reach([(10.0, 2.0), (10.5, 2.0)], 10.0, 11.0, 0.0, 1.6791) is None
    # the last sample before t0 is below the threshold: a crossing at 10.02
    before = [(9.99, 0.0), (10.02, 1.6)]
    assert qc.first_reach(before, 10.0, 11.0, 0.0, 1.68) == pytest.approx(0.02)
    # past it at t0, then back below, then past again: timed from the crossing
    noisy = [(9.99, 1.6), (10.1, 1.0), (10.3, 1.6)]
    assert qc.first_reach(noisy, 10.0, 11.0, 0.0, 1.68) == pytest.approx(0.3)


def test_last_value_is_the_last_sample_in_the_window():
    samples = [(1.0, 5.0), (1.5, 7.0), (2.0, 9.0)]
    assert qc.last_value(samples, 1.0, 2.0) == 7.0
    assert qc.last_value(samples, 3.0, 4.0) is None


def quaternion(roll, pitch, yaw):
    """Z-Y-X (yaw, then pitch, then roll) Euler angles in rad -> (w, x, y, z),
    written out here so the test does not lean on the code under test."""
    cr, sr = math.cos(roll / 2), math.sin(roll / 2)
    cp, sp = math.cos(pitch / 2), math.sin(pitch / 2)
    cy, sy = math.cos(yaw / 2), math.sin(yaw / 2)
    return (
        cr * cp * cy + sr * sp * sy,
        sr * cp * cy - cr * sp * sy,
        cr * sp * cy + sr * cp * sy,
        cr * cp * sy - sr * sp * cy,
    )


@pytest.mark.parametrize("angles", [(10.0, -20.0, 30.0), (-15.0, 12.0, -170.0)])
def test_euler_from_quaternion_round_trips_combined_angles(angles):
    radians = [math.radians(a) for a in angles]
    got = qc.euler_from_quaternion(*quaternion(*radians))
    assert [math.degrees(a) for a in got] == pytest.approx(list(angles))


def test_euler_from_quaternion_inverts_flight_interfaces_quaternion():
    # The px4 backend's own conversion (px4_logic), when its package is in
    # the checkout; CI's sim-smoke-python job has the whole repo
    src = (
        pathlib.Path(__file__).resolve().parents[3]
        / "flight_interface"
        / "flight_interface"
    )
    sys.path.insert(0, str(src))
    try:
        px4_logic = pytest.importorskip("flight_interface.px4_logic")
    finally:
        sys.path.remove(str(src))
    radians = [math.radians(a) for a in (8.0, -14.0, 120.0)]
    got = qc.euler_from_quaternion(*px4_logic.quaternion_from_euler(*radians))
    assert list(got) == pytest.approx(radians)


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
    assert [(r.change.axis, r.change.after) for r in rows] == [
        ("roll", 10.0),
        ("roll", 0.0),
    ]
    assert rows[0].to_px4 == pytest.approx(20.0)
    assert rows[0].to_drone == pytest.approx(150.0)
    assert rows[0].px4_got == 10.0
    assert rows[1].to_px4 == pytest.approx(20.0)
    assert rows[1].to_drone == pytest.approx(200.0)
    assert qc.received_check(rows).ok
    table = qc.timing_table(rows)
    assert "| roll + | roll | +0.00 | +10.00 | +10.00 | 20.0 | 150.0 |" in table
    assert (
        "to PX4: median 20.0 ms, max 20.0 ms over 2 of 2 changes; 0 not reached"
        in table
    )
    assert (
        "response: median 175.0 ms, max 200.0 ms over 2 of 2 changes; 0 not reached"
        in table
    )


def test_a_wrong_value_at_px4_fails_even_past_90_percent():
    # Thiago's example (#267 review): yaw +300 is -75, capped to -45, but PX4
    # gets -670 (no cap); roll +300 is 1.68 deg, but PX4 gets 15
    steps = [
        LEVEL,
        qc.Step("yaw_rate +300", 1.0, 0.0, 0.0, -75.0),
        qc.Step("roll +300", 1.0, 1.68, 0.0, 0.0),
    ]
    sends = sends_for(steps)
    received = {
        "yaw_rate": [(100.0, 0.0), (100.51, -670.0), (101.51, 0.0)],
        "roll": [(100.0, 0.0), (101.51, 15.0)],
    }
    rows = qc.timings(steps, sends, received, {})
    # both pass 90 % of the way, as before the fix
    assert [r.to_px4 is not None for r in rows] == [True, True, True]
    check = qc.received_check(rows)
    assert not check.ok
    assert "yaw_rate +300 yaw_rate: got -670.00, not -45.00" in check.detail
    assert "roll +300 roll: got +15.00, not +1.68" in check.detail
    assert "| roll +300 | roll | +0.00 | +1.68 | +15.00 |" in qc.timing_table(rows)


def test_the_value_within_the_tolerance_passes():
    steps = [LEVEL, qc.Step("roll +300", 1.0, 1.68, 0.0, 0.0)]
    received = {"roll": [(100.0, 0.0), (100.52, 1.68 + 0.09)]}
    rows = qc.timings(steps, sends_for(steps), received, {})
    assert qc.received_check(rows).ok
    received = {"roll": [(100.0, 0.0), (100.52, 1.68 + 0.11)]}
    rows = qc.timings(steps, sends_for(steps), received, {})
    assert not qc.received_check(rows).ok


def test_px4_is_timed_only_within_its_step():
    # PX4 gets the roll only after the next step started: not reached, even
    # though a later sample has the value
    steps = [
        LEVEL,
        qc.Step("roll +", 1.0, 10.0, 0.0, 0.0),
        qc.Step("pitch +", 1.0, 0, 5.0, 0),
    ]
    received = {"roll": [(100.0, 0.0), (101.6, 10.0)]}
    rows = qc.timings(steps, sends_for(steps), received, {})
    assert rows[0].to_px4 is None
    assert rows[0].px4_got is None
    assert not qc.received_check(rows).ok


def test_the_response_window_runs_to_the_next_change_on_its_axis():
    # roll +, then a pitch step (roll unchanged), then roll back to level:
    # the roll response may take until the roll change at 102.5, not 101.5
    steps = [
        LEVEL,
        qc.Step("roll +", 1.0, 10.0, 0.0, 0.0),
        qc.Step("pitch +", 1.0, 10.0, 5.0, 0.0),
        LEVEL,
    ]
    sends = sends_for(steps)
    response = {"roll": [(100.4, 0.0), (101.8, 9.5), (102.6, 0.5)]}
    rows = qc.timings(steps, sends, {}, response)
    roll_up = [r for r in rows if r.change.axis == "roll"][0]
    assert roll_up.to_drone == pytest.approx(1300.0)
    # a response after the next change on the axis is not counted
    late = {"roll": [(100.4, 0.0), (102.6, 9.5)]}
    rows = qc.timings(steps, sends, {}, late)
    roll_up = [r for r in rows if r.change.axis == "roll"][0]
    assert roll_up.to_drone is None
    assert "not reached" in qc.timing_table(rows)


def test_the_last_change_on_an_axis_is_timed_to_the_end():
    steps = [LEVEL, qc.Step("roll +", 1.0, 10.0, 0.0, 0.0), LEVEL]
    response = {"roll": [(100.4, 0.0), (101.0, 9.5), (101.6, 5.0), (105.0, 0.5)]}
    rows = qc.timings(steps, sends_for(steps), {}, response)
    assert rows[1].to_drone == pytest.approx(3500.0)


def test_a_change_never_sent_or_never_received_fails():
    steps = [LEVEL, qc.Step("pitch +", 1.0, 0.0, 5.0, 0.0)]
    sends = [(100.0, 0)]  # the pitch step was never sent
    rows = qc.timings(steps, sends, {}, {})
    assert rows[0][1:] == (None, None, None)
    check = qc.received_check(rows)
    assert not check.ok
    assert "pitch + pitch" in check.detail
    assert (
        "| pitch + | pitch | +0.00 | +5.00 | none | not reached |"
        in qc.timing_table(rows)
    )
    assert "response: no change reached" in qc.timing_table(rows)
    assert not qc.received_check([]).ok


def test_median():
    assert qc.median([3, 1, 2]) == 2
    assert qc.median([4, 1, 2, 3]) == 2.5
    assert qc.median([]) is None


def test_send_rate_check():
    steps = [qc.Step("level", 1.0, 0, 0, 0)]
    check = qc.send_rate_check(sends_for(steps))
    assert check.ok
    # 50 sends 20 ms apart: 49 intervals in 0.98 s = 50.0 Hz, not 51
    assert check.detail == "50.0 Hz, 50 sends"
    slow = sends_for(steps, rate_hz=40.0)
    assert not qc.send_rate_check(slow).ok
    assert not qc.send_rate_check([(1.0, 0)]).ok
    assert not qc.send_rate_check([(1.0, 0), (1.0, 0)]).ok


def test_airborne_check():
    assert qc.airborne_check([(0.0, 2.0), (1.0, 1.4)]).ok
    assert not qc.airborne_check([(0.0, 2.0), (1.0, 0.3)]).ok
    assert not qc.airborne_check([]).ok
    assert not qc.airborne_check([(0.0, float("nan"))]).ok
    # min() skips a NaN after a number: only the guard catches it
    assert not qc.airborne_check([(0.0, 2.0), (1.0, float("nan"))]).ok
    # exactly the limit still passes
    assert qc.airborne_check([(0.0, qc.MIN_HEIGHT_M)]).ok
    assert "during the whole sequence" in qc.airborne_check([(0.0, 2.0)]).name
