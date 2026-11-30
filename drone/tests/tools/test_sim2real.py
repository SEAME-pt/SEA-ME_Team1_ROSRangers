"""Unit tests of drone/tools/sim2real (#244): the command sequence and the
run-log analysis. No SITL, no drone."""

import csv
import pathlib
import sys

import pytest

sys.path.insert(
    0,
    str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "sim2real"),
)

import analyze  # noqa: E402
import sequence  # noqa: E402


def test_the_sequence_starts_and_ends_level():
    steps = sequence.steps()
    for step in (steps[0], steps[-1]):
        assert (step.roll, step.pitch, step.yaw_rate) == (0, 0, 0)
        assert step.seconds == sequence.START_END_S


def test_every_axis_gets_both_signs_and_both_amplitudes():
    moves = [s for s in sequence.steps() if (s.roll, s.pitch, s.yaw_rate) != (0, 0, 0)]
    assert len(moves) == len(sequence.AXES) * len(sequence.AMPLITUDES) * 2
    for step in moves:
        values = [v for v in (step.roll, step.pitch, step.yaw_rate) if v != 0]
        assert len(values) == 1, step  # one axis at a time
        assert abs(values[0]) in sequence.AMPLITUDES


def test_a_level_step_sits_between_two_moves():
    steps = sequence.steps()
    for before, after in zip(steps, steps[1:]):
        both_move = before.name not in ("level", "level start") and after.name not in (
            "level",
            "level end",
        )
        assert not both_move, (before.name, after.name)


def test_the_script_is_about_twenty_seconds():
    # 12 moves x (1 s + 0.5 s level) + 2 x 2 s = 22 s
    assert sequence.total_seconds() == pytest.approx(22.0)


def test_expected_rc_is_the_gateways_mapping():
    # Roll +300 -> 1650 us, full yaw left -> 1000 us; throttle 0 -> 1000 us
    roll = sequence.Step("roll +300", 1.0, roll=300)
    assert sequence.expected_rc(roll)[:4] == [1650, 1500, 1000, 1500]
    yaw = sequence.Step("yaw_rate -1000", 1.0, yaw_rate=-1000)
    assert sequence.expected_rc(yaw)[:4] == [1500, 1500, 1000, 1000]
    assert sequence.expected_rc(roll)[4:] == [1500] * 4  # aux never driven


def write_log(path, rows):
    fields = [
        "t_send_s",
        "step",
        "cmd_roll",
        "cmd_pitch",
        "cmd_yaw",
        "t_read_s",
        "rc_roll",
        "rc_pitch",
        "rc_yaw",
    ]
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        writer.writerows(rows)


def test_latency_is_first_matching_reading_minus_the_steps_first_send(tmp_path):
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            # level: reads level at once
            (0.00, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "level", 1500, 1500, 1500, 0.024, 1500, 1500, 1500),
            # roll step: the FC shows it on the second reading (0.064 - 0.04)
            (0.04, "roll +300", 1650, 1500, 1500, 0.044, 1500, 1500, 1500),
            (0.06, "roll +300", 1650, 1500, 1500, 0.064, 1650, 1500, 1500),
            (0.08, "roll +300", 1650, 1500, 1500, "", "", "", ""),  # no reply
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    latencies = {r.step: r.latency_s for r in summary.steps}
    assert latencies["level"] == pytest.approx(0.004)
    assert latencies["roll +300"] == pytest.approx(0.024)
    assert summary.missing_readings == 1
    assert summary.send_rate_hz == pytest.approx(50.0)
    assert "2 steps" in analyze.report(summary)


def test_a_step_that_never_reaches_the_fc_is_named(tmp_path):
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "pitch -1000", 1500, 1000, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "pitch -1000", 1500, 1000, 1500, 0.024, 1500, 1500, 1500),
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    assert summary.steps[0].latency_s is None
    assert "never reached the FC: pitch -1000" in analyze.report(summary)


def test_two_level_blocks_stay_apart(tmp_path):
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "yaw_rate +300", 1500, 1500, 1650, 0.024, 1500, 1500, 1650),
            (0.04, "level", 1500, 1500, 1500, 0.044, 1500, 1500, 1500),
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    assert [r.step for r in summary.steps] == ["level", "yaw_rate +300", "level"]


def test_percentile_is_nearest_rank():
    values = list(range(1, 101))  # 1..100
    assert analyze.percentile(values, 0.99) == 99
    assert analyze.percentile(values, 0.5) == 50
    assert analyze.percentile([7], 0.99) == 7


def test_the_plot_is_written(tmp_path):
    pytest.importorskip("matplotlib")  # in CI (requirements.txt); not on every laptop
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "roll +300", 1650, 1500, 1500, 0.024, 1650, 1500, 1500),
        ],
    )
    out = tmp_path / "run.png"
    analyze.plot(analyze.read_log(log), out)
    assert out.stat().st_size > 0
