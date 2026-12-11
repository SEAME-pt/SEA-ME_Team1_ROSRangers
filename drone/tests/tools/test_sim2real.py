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
            # level: the FC already shows it, so it is left out
            (0.00, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "level", 1500, 1500, 1500, 0.024, 1500, 1500, 1500),
            # roll step: the FC shows it on the second reading (0.064 - 0.04)
            (0.04, "roll +300", 1650, 1500, 1500, 0.044, 1500, 1500, 1500),
            (0.06, "roll +300", 1650, 1500, 1500, 0.064, 1650, 1500, 1500),
            (0.08, "roll +300", 1650, 1500, 1500, "", "", "", ""),  # no reply
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    results = {r.step: r for r in summary.steps}
    assert not results["level"].changed
    assert results["level"].latency_s is None
    assert results["roll +300"].latency_s == pytest.approx(0.024)
    assert summary.latencies_s == [pytest.approx(0.024)]
    assert summary.missing_readings == 1
    assert summary.send_rate_hz == pytest.approx(50.0)
    assert "1 steps (1 unchanged left out)" in analyze.report(summary)


def test_a_level_after_a_level_is_left_out(tmp_path):
    # #263 review: "level end" right after a "level" sends nothing new
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "level start", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "yaw_rate +300", 1500, 1500, 1650, 0.024, 1500, 1500, 1650),
            (0.04, "level", 1500, 1500, 1500, 0.044, 1500, 1500, 1500),
            (0.06, "level end", 1500, 1500, 1500, 0.064, 1500, 1500, 1500),
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    # level start: the FC already shows it; level end: same as the level before
    assert [r.changed for r in summary.steps] == [False, True, True, False]


def test_the_axis_filter_compares_yaw_only(tmp_path):
    # #263 review: with mask 8 the FC keeps the radio's roll and pitch
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            # mask 8: the FC keeps the radio's roll and pitch (1498, 1503)
            (0.00, "level start", 1500, 1500, 1500, 0.004, 1498, 1503, 1500),
            (0.02, "roll +300", 1650, 1500, 1500, 0.024, 1498, 1503, 1500),
            (0.04, "level", 1500, 1500, 1500, 0.044, 1498, 1503, 1500),
            (0.06, "yaw_rate +300", 1500, 1500, 1650, 0.064, 1498, 1503, 1500),
            (0.08, "yaw_rate +300", 1500, 1500, 1650, 0.084, 1498, 1503, 1650),
            (0.10, "level", 1500, 1500, 1500, 0.104, 1498, 1503, 1500),
        ],
    )
    rows = analyze.read_log(log)
    all_axes = analyze.summarize(rows)
    # Without --axes nothing matches the radio's 1498 / 1503
    assert all(r.latency_s is None for r in all_axes.steps)
    assert "never reached the FC:" in analyze.report(all_axes)
    yaw = analyze.summarize(rows, ("yaw",))
    changed = [r.step for r in yaw.steps if r.changed]
    # The yaw step and its return to level; roll and the first levels send
    # no new yaw. Comparing all three axes would never match 1498 / 1503.
    assert changed == ["yaw_rate +300", "level"]
    assert yaw.latencies_s == [pytest.approx(0.024), pytest.approx(0.004)]
    assert "never reached" not in analyze.report(yaw)


def test_analyze_refuses_an_unknown_axis(tmp_path):
    log = tmp_path / "run.csv"
    write_log(log, [(0.0, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500)])
    with pytest.raises(SystemExit, match="unknown axes"):
        analyze.main([str(log), "--axes", "throttle"])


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


# --- run 3 (drone): msp_check.py rc --log and merge.py

import merge  # noqa: E402

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[3] / "drone" / "tools" / "bench")
)
import msp_check  # noqa: E402


def test_rc_log_row_names_the_first_four_channels_and_the_rtt():
    row = msp_check.rc_log_row(
        12.5, [1650, 1500, 1520, 1000, 1500, 1500, 1500, 1500], 0.008
    )
    assert row == {
        "t_read_s": "12.500000",
        "rc_roll": 1650,
        "rc_pitch": 1500,
        "rc_yaw": 1520,  # MSP_RC order: roll, pitch, yaw, throttle
        "rc_throttle": 1000,
        "rtt_s": "0.008000",
    }


@pytest.mark.parametrize(
    "scheduled, now, expected",
    [
        (1.00, 1.005, 1.02),  # on time: the next slot
        (1.00, 1.019, 1.02),
        (1.00, 1.051, 1.06),  # late: skip the missed slots, no burst
        (1.00, 1.06, 1.08),
    ],
)
def test_rc_polls_on_a_fixed_grid(scheduled, now, expected):
    # #263 review: the period was the round trip plus 1/rate
    assert msp_check.next_poll(scheduled, now, 0.02) == pytest.approx(expected)


def test_the_rtt_column_does_not_break_analyze(tmp_path):
    reads = tmp_path / "reads.csv"
    with open(reads, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=msp_check.RC_LOG_FIELDS)
        writer.writeheader()
        writer.writerow(msp_check.rc_log_row(1.0, [1500, 1500, 1650, 1000], 0.004))
    assert analyze.read_reads(reads)[0].rc == (1500, 1500, 1650)


def send(t, step="level", roll=1500):
    return {
        "t_send_s": str(t),
        "step": step,
        "cmd_roll": str(roll),
        "cmd_pitch": "1500",
        "cmd_yaw": "1500",
    }


def reading(t, roll=1500):
    return {
        "t_read_s": str(t),
        "rc_roll": str(roll),
        "rc_pitch": "1500",
        "rc_yaw": "1500",
        "rc_throttle": "1000",
    }


def test_each_send_gets_the_first_reading_before_the_next_send():
    # #263 review: two readings in one gap; the first one times the step
    sends = [send(1.00), send(1.02), send(1.04)]
    reads = [reading(1.005, 1490), reading(1.015, 1500), reading(1.045)]
    rows = merge.merge(sends, reads)
    assert [r["t_read_s"] for r in rows] == ["1.005", "", "1.045"]
    assert rows[0]["rc_roll"] == "1490"  # the earlier of the two readings
    assert rows[1]["rc_roll"] == ""  # no reading between 1.02 and 1.04


def test_two_readings_in_one_gap_give_the_first_ones_latency(tmp_path):
    # 1.000 s send, readings at 1.005 and 1.015 s both show the step: 5 ms
    sends = [send(0.98), send(1.00, "roll +300", 1650), send(1.02, "roll +300", 1650)]
    reads = [reading(0.985), reading(1.005, 1650), reading(1.015, 1650)]
    out = tmp_path / "run.csv"
    merge.write_run(out, merge.merge(sends, reads))
    summary = analyze.summarize(analyze.read_log(out))
    assert summary.latencies_s == [pytest.approx(0.005)]


def test_merged_rows_feed_analyze(tmp_path):
    sends = [send(0.00), send(0.02, "roll +300", 1650), send(0.04, "roll +300", 1650)]
    reads = [reading(0.005), reading(0.025), reading(0.045, 1650)]
    out = tmp_path / "run.csv"
    merge.write_run(out, merge.merge(sends, reads))
    summary = analyze.summarize(analyze.read_log(out))
    latencies = {r.step: r.latency_s for r in summary.steps}
    assert latencies["roll +300"] == pytest.approx(0.025)  # 0.045 - 0.02
    assert summary.missing_readings == 0


def test_merge_sorts_its_inputs():
    rows = merge.merge([send(0.02), send(0.00)], [reading(0.025), reading(0.005)])
    assert [r["t_send_s"] for r in rows] == ["0.0", "0.02"]
    assert [r["t_read_s"] for r in rows] == ["0.005", "0.025"]


# --- stick units <-> degrees (Betaflight's ACTUAL curve, #244)


def test_deflection_follows_the_esps_microseconds():
    assert sequence.deflection(300) == pytest.approx(0.3)
    assert sequence.deflection(-1000) == pytest.approx(-1.0)
    assert sequence.deflection(1) == 0.0  # 1 unit rounds to 1500 us (v / 2)


def test_the_angle_target_is_not_linear_in_the_stick():
    assert sequence.angle_deg(1000) == pytest.approx(15.0)
    assert sequence.angle_deg(300) == pytest.approx(15 * 75 / 670)  # 1.68 deg
    assert sequence.angle_deg(-300) == pytest.approx(-sequence.angle_deg(300))


def test_yaw_rate_at_full_stick_is_the_default_max_rate():
    assert sequence.yaw_rate_dps(1000) == pytest.approx(670.0)
    assert sequence.yaw_rate_dps(300) == pytest.approx(75.0)


@pytest.mark.parametrize("deg", [-15.0, -5.0, 0.0, 1.0, 5.0, 10.0, 15.0])
def test_units_for_angle_inverts_angle_deg(deg):
    # Within one microsecond (2 units) of the target, the ESP's resolution
    units = sequence.units_for_angle(deg)
    step = sequence.angle_deg(2)  # the angle of one microsecond near the middle
    slope_margin = 0.05  # deg: one microsecond at full deflection is ~0.03 deg
    assert sequence.angle_deg(units) == pytest.approx(deg, abs=max(step, slope_margin))


def test_the_guards_yaw_cap_in_stick_units():
    assert sequence.units_for_yaw_rate(45.0) == 222
    assert sequence.units_for_yaw_rate(-45.0) == -222
    assert sequence.yaw_rate_dps(222) == pytest.approx(45.0, abs=0.7)


def test_the_first_steps_check_uses_the_first_row_with_a_reading(tmp_path):
    # #263 review: level start's first send has no reading (normal after
    # merge.py); its second shows the level, so it is unchanged, not a 24 ms
    # readback sample
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "level start", 1500, 1500, 1500, "", "", "", ""),
            (0.02, "level start", 1500, 1500, 1500, 0.024, 1500, 1500, 1500),
            (0.04, "yaw_rate +300", 1500, 1500, 1650, 0.045, 1500, 1500, 1650),
        ],
    )
    summary = analyze.summarize(analyze.read_log(log), ("yaw",))
    assert [r.changed for r in summary.steps] == [False, True]
    assert summary.latencies_s == [pytest.approx(0.005)]


def test_a_reading_with_a_missing_channel_counts_as_none(tmp_path):
    log = tmp_path / "run.csv"
    write_log(log, [(0.0, "level", 1500, 1500, 1500, 0.004, 1500, "", 1500)])
    rows = analyze.read_log(log)
    assert rows[0].rc is None and rows[0].t_read is None


def test_analyze_ignores_an_empty_axis_entry(tmp_path, capsys):
    log = tmp_path / "run.csv"
    write_log(log, [(0.0, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500)])
    analyze.main([str(log), "--axes", "yaw,"])
    assert "1 setpoints" in capsys.readouterr().out


# --- run 3 sender: player.py (ground_link.py key `p`)

import player  # noqa: E402


def test_the_player_walks_the_steps_in_time():
    steps = [sequence.Step("a", 2.0), sequence.Step("b", 1.0, roll=300)]
    p = player.SequencePlayer(steps)
    assert p.current(10.0) is None  # not started
    p.start(10.0)
    assert p.current(11.99).name == "a"
    assert p.current(12.0).name == "b"
    assert p.current(13.0) is None  # past the end
    p.stop()
    assert not p.playing and p.current(10.5) is None


def test_the_default_player_plays_the_whole_sequence():
    p = player.SequencePlayer()
    p.start(0.0)
    assert p.current(0.0).name == "level start"
    assert p.current(sequence.total_seconds() - 0.01).name == "level end"
    assert p.current(sequence.total_seconds()) is None


def test_the_sends_log_feeds_merge(tmp_path):
    path = tmp_path / "sends.csv"
    log = player.SendsLog(path)
    roll = sequence.Step("roll +300", 1.0, roll=300)
    log.write(5.0, roll)
    log.close()
    rows = merge.read_csv(path)
    assert rows == [
        {
            "t_send_s": "5.000000",
            "step": "roll +300",
            "cmd_roll": "1650",
            "cmd_pitch": "1500",
            "cmd_yaw": "1500",
        }
    ]
    merged = merge.merge(rows, [reading(5.004, 1650)])
    assert merged[0]["rc_roll"] == "1650"


def test_ground_link_opens_the_player_and_its_log(tmp_path):
    import ground_link

    p, log = ground_link.open_sequence(tmp_path / "sends.csv")
    try:
        assert not p.playing
        assert len(p.steps) == len(sequence.steps())
    finally:
        log.close()
    assert (tmp_path / "sends.csv").read_text().startswith("t_send_s,step,")


# --- #263 review points 4 and 5: timing against the raw readings


def write_sends(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["t_send_s", "step", "cmd_roll", "cmd_pitch", "cmd_yaw"])
        writer.writerows(rows)


def write_reads(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["t_read_s", "rc_roll", "rc_pitch", "rc_yaw", "rc_throttle"])
        writer.writerows(rows)


def test_a_step_is_timed_to_its_first_matching_raw_reading(tmp_path):
    # Point 5: sends at 1.00 and 1.02; readings at 1.002 (old value),
    # 1.012 (new) and 1.022 (new). One reading per send would give 22 ms.
    sends, reads = tmp_path / "sends.csv", tmp_path / "reads.csv"
    write_sends(
        sends,
        [
            (0.98, "level start", 1500, 1500, 1500),
            (1.00, "yaw_rate +300", 1500, 1500, 1650),
            (1.02, "yaw_rate +300", 1500, 1500, 1650),
        ],
    )
    write_reads(
        reads,
        [
            (0.985, 1500, 1500, 1500, 1000),
            (1.002, 1500, 1500, 1500, 1000),
            (1.012, 1500, 1500, 1650, 1000),
            (1.022, 1500, 1500, 1650, 1000),
        ],
    )
    summary = analyze.summarize(
        analyze.read_log(sends), ("yaw",), analyze.read_reads(reads)
    )
    assert summary.latencies_s == [pytest.approx(0.012)]
    assert summary.missing_readings == 0


def test_changed_is_judged_against_what_the_fc_showed(tmp_path):
    # Point 4: mask 8 analysed on all axes. The FC never takes the roll step
    # (it shows the radio's 1500), so the level after it sends nothing new
    # to the FC and is left out, not timed as a ~4 ms readback.
    log = tmp_path / "run.csv"
    write_log(
        log,
        [
            (0.00, "level start", 1500, 1500, 1500, 0.004, 1500, 1500, 1500),
            (0.02, "roll +300", 1650, 1500, 1500, 0.024, 1500, 1500, 1500),
            (0.04, "level", 1500, 1500, 1500, 0.044, 1500, 1500, 1500),
        ],
    )
    summary = analyze.summarize(analyze.read_log(log))
    assert [r.changed for r in summary.steps] == [False, True, False]
    assert summary.latencies_s == []
    assert "never reached the FC: roll +300" in analyze.report(summary)


def test_analyze_reads_a_sends_log_and_a_reads_log(tmp_path, capsys):
    sends, reads = tmp_path / "sends.csv", tmp_path / "reads.csv"
    write_sends(
        sends,
        [
            (0.00, "level start", 1500, 1500, 1500),
            (0.02, "yaw_rate +300", 1500, 1500, 1650),
        ],
    )
    write_reads(
        reads, [(0.005, 1500, 1500, 1500, 1000), (0.031, 1500, 1500, 1650, 1000)]
    )
    analyze.main([str(sends), "--reads", str(reads), "--axes", "yaw"])
    out = capsys.readouterr().out
    assert "1 steps (1 unchanged left out): median 11.0 ms" in out


# --- #265 review: ground_link.Sticks (points 1, 4, 5) and analyze (6, 7, 8)


def sticks_playing(tmp_path):
    import ground_link

    s = ground_link.Sticks()
    message = s.play(100.0, True, tmp_path / "sends.csv")
    assert message.startswith("playing"), message
    return s


def test_a_new_session_stops_the_sequence(tmp_path):
    # Point 1: the reconnect path calls stop_sequence(), then neutral()
    s = sticks_playing(tmp_path)
    s.stop_sequence()
    s.neutral()
    mode, roll, pitch, yaw, step, done = s.next_frame(105.0)  # mid-sequence
    assert (mode, roll, pitch, yaw, step) == (0, 0, 0, 0, None)
    assert not s.playing


def test_r_during_the_sequence_never_brings_back_an_old_move(tmp_path):
    # #265 re-review: m 300, then p, then R (ARM on the new session). After
    # R the FC must get neutral, not the roll from before the sequence.
    import ground_link

    s = ground_link.Sticks()
    s.move(300)
    s.play(100.0, True, tmp_path / "sends.csv")
    assert s.on_new_session(arm_it=True) is None
    assert s.next_frame(105.0)[:5] == (0, 0, 0, 0, None)


def test_r_keeps_an_m_move_when_no_sequence_played():
    import ground_link

    s = ground_link.Sticks()
    s.move(300)
    s.on_new_session(arm_it=True)
    assert s.next_frame(1.0)[:4] == (1, 300, 0, 0)


def test_a_new_session_without_r_goes_neutral_and_says_so(tmp_path):
    s = sticks_playing(tmp_path)
    said = s.on_new_session(arm_it=False)
    assert "sticks neutral" in said
    assert s.next_frame(105.0)[:5] == (0, 0, 0, 0, None)


@pytest.mark.parametrize("how", ["neutral", "move"])
def test_n_m_and_s_stop_the_sequence(tmp_path, how):
    # Point 4: `s` calls neutral() too, so `u` resumes neutral, as RESUME needs
    s = sticks_playing(tmp_path)
    if how == "neutral":
        s.neutral()
        assert s.next_frame(105.0)[:4] == (0, 0, 0, 0)
    else:
        s.move(300)
        assert s.next_frame(105.0)[:4] == (1, 300, 0, 0)
    assert not s.playing


def test_p_is_refused_unless_streaming_and_while_playing(tmp_path):
    # Point 5
    import ground_link

    s = ground_link.Sticks()
    assert "not STREAMING" in s.play(100.0, False, tmp_path / "sends.csv")
    assert not s.playing
    s = sticks_playing(tmp_path)
    assert "already playing" in s.play(101.0, True, tmp_path / "sends.csv")


def test_the_sequence_ends_neutral_with_a_message(tmp_path):
    s = sticks_playing(tmp_path)
    mode, roll, pitch, yaw, step, done = s.next_frame(100.0 + sequence.total_seconds())
    assert (mode, roll, step) == (0, 0, None)
    assert done.startswith("sequence done")
    assert not s.playing


def test_each_p_writes_a_new_sends_log(tmp_path):
    import ground_link

    first = ground_link.sends_log_path(tmp_path / "sends.csv", 0.0)
    later = ground_link.sends_log_path(tmp_path / "sends.csv", 3600.0)
    assert first != later
    assert first.name.startswith("sends_") and first.suffix == ".csv"
    s = sticks_playing(tmp_path)
    s.log_send(100.5, s.next_frame(100.5)[4])
    s.neutral()  # closes the log
    assert s.sends_path.read_text().count("\n") == 2  # header + one send


def test_the_last_steps_window_ends_one_period_after_it(tmp_path):
    # Point 6: a reading 5 s later (another command) is not its latency
    sends, reads = tmp_path / "sends.csv", tmp_path / "reads.csv"
    write_sends(
        sends,
        [
            (0.00, "level start", 1500, 1500, 1500),
            (0.02, "yaw_rate +300", 1500, 1500, 1650),
            (0.04, "yaw_rate +300", 1500, 1500, 1650),
        ],
    )
    write_reads(
        reads,
        [
            (0.005, 1500, 1500, 1500, 1000),
            (0.025, 1500, 1500, 1500, 1000),
            (0.045, 1500, 1500, 1500, 1000),
            (5.0, 1500, 1500, 1650, 1000),
        ],
    )
    summary = analyze.summarize(
        analyze.read_log(sends), ("yaw",), analyze.read_reads(reads)
    )
    assert summary.latencies_s == []
    assert "never reached the FC: yaw_rate +300" in analyze.report(summary)


def test_a_step_with_no_readings_is_flagged_not_dropped(tmp_path):
    # Point 7: the only readings are long before; msp_check stopped mid-run
    sends, reads = tmp_path / "sends.csv", tmp_path / "reads.csv"
    write_sends(
        sends,
        [
            (1.00, "level start", 1500, 1500, 1500),
            (1.02, "yaw_rate +300", 1500, 1500, 1650),
            (1.04, "level", 1500, 1500, 1500),
        ],
    )
    write_reads(reads, [(0.5, 1500, 1500, 1500, 1000), (0.9, 1500, 1500, 1650, 1000)])
    summary = analyze.summarize(
        analyze.read_log(sends), ("yaw",), analyze.read_reads(reads)
    )
    assert all(r.no_readings for r in summary.steps)
    text = analyze.report(summary)
    assert "no readings while sent: level start, yaw_rate +300, level" in text
    assert "never reached" not in text


def test_analyze_refuses_no_axes(tmp_path):
    # Point 8
    log = tmp_path / "run.csv"
    write_log(log, [(0.0, "level", 1500, 1500, 1500, 0.004, 1500, 1500, 1500)])
    with pytest.raises(SystemExit, match="no axes"):
        analyze.main([str(log), "--axes", ","])


def test_rc_refuses_rate_zero_and_closes_the_client(monkeypatch):
    closed = []

    class FakeClient:
        def close(self):
            closed.append(True)

    monkeypatch.setattr(msp_check, "make_client", lambda args: (FakeClient(), "fake"))
    args = type("Args", (), {"rate": 0, "log": None, "timeout": 0.1})()
    with pytest.raises(SystemExit, match="--rate"):
        msp_check.cmd_rc(args)
    assert closed == [True]


# --- #265 re-review: leaving STREAMING, a stale STATE, the last window


def test_leaving_streaming_stops_the_sequence(tmp_path):
    import ground_link

    from sd_protocol.messages import EspState

    s = sticks_playing(tmp_path)
    assert s.on_state(EspState.STREAMING) is None
    assert s.playing
    said = s.on_state(EspState.LINK_FAILSAFE)
    assert "left STREAMING" in said
    assert s.next_frame(105.0)[:5] == (0, 0, 0, 0, None)
    assert ground_link.Sticks().on_state(EspState.LINK_FAILSAFE) is None


def test_p_needs_a_fresh_streaming_state():
    import ground_link

    from sd_protocol.messages import EspState

    class State:
        esp_state = EspState.STREAMING

    assert ground_link.streaming_now(State(), 0.2)
    assert not ground_link.streaming_now(State(), ground_link.STATE_STALE_S)
    assert not ground_link.streaming_now(None, 0.0)
    State.esp_state = EspState.SESSION_IDLE
    assert not ground_link.streaming_now(State(), 0.2)


def test_the_sends_log_name_has_the_date():
    import ground_link

    path = ground_link.sends_log_path("results/sends.csv", 0.0)
    assert len(path.stem.split("_")[1]) == 10  # YYYY-MM-DD
    assert path.parent.name == "results"


def test_the_last_window_and_the_missing_count_agree(tmp_path):
    # One yaw send at 1.0, readings at 0.99 and 1.025: the step has a
    # reading in its window and the send is not counted as missing
    sends, reads = tmp_path / "sends.csv", tmp_path / "reads.csv"
    write_sends(sends, [(1.0, "yaw_rate +300", 1500, 1500, 1650)])
    write_reads(
        reads, [(0.99, 1500, 1500, 1500, 1000), (1.025, 1500, 1500, 1650, 1000)]
    )
    summary = analyze.summarize(
        analyze.read_log(sends), ("yaw",), analyze.read_reads(reads)
    )
    assert summary.missing_readings == 0
    assert summary.latencies_s == [pytest.approx(0.025)]
    assert "no readings" not in analyze.report(summary)


# --- run1_steps.py: the sequence in degrees for PX4 SITL (run 1) -----------

import json  # noqa: E402

import run1_steps  # noqa: E402

SIM_SMOKE = pathlib.Path(__file__).resolve().parents[3] / (
    "drone/ground/src/simulation/sim_smoke"
)


def test_run1_steps_follow_the_sequence():
    document = run1_steps.steps_document()
    names = [row["name"] for row in document["steps"]]
    assert names == [step.name for step in sequence.steps()]
    assert document["rate_hz"] == sequence.RATE_HZ
    seconds = sum(row["seconds"] for row in document["steps"])
    assert seconds == pytest.approx(sequence.total_seconds())


def test_run1_steps_use_betaflights_curve_and_the_flu_signs():
    rows = {row["name"]: row for row in run1_steps.steps_document()["steps"]}
    # 300 units -> 1.68 deg, 1000 -> angle_limit 15 deg (sequence.py)
    assert rows["roll +300"]["roll_deg"] == pytest.approx(1.6791, abs=1e-3)
    assert rows["pitch -1000"]["pitch_deg"] == pytest.approx(-15.0)
    # Betaflight's yaw stick + turns right; /control/attitude_setpoint's + is left
    assert rows["yaw_rate +300"]["yaw_rate_dps"] == pytest.approx(-75.0)
    assert rows["yaw_rate -1000"]["yaw_rate_dps"] == pytest.approx(670.0)
    assert rows["roll +300"]["units"] == {"roll": 300, "pitch": 0, "yaw_rate": 0}
    assert rows["level start"]["roll_deg"] == 0.0


def test_run1_steps_file_is_what_the_scenario_reads(tmp_path, monkeypatch):
    out = tmp_path / "sim-sequence" / "steps.json"
    assert run1_steps.main([str(out)]) == 0
    monkeypatch.syspath_prepend(str(SIM_SMOKE))
    from sim_smoke import sequence_checks

    rate_hz, steps = sequence_checks.load_steps(out.read_text())
    assert rate_hz == sequence.RATE_HZ
    assert len(steps) == len(sequence.steps())
    assert json.loads(out.read_text())["steps"][1]["name"] == steps[1].name
